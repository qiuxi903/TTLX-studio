//! TTLX Studio desktop UI (egui/eframe).

use crate::bridge::{find_project_root, spawn_agent, AgentProcess, BridgeMsg};
use crate::models::*;
use crate::theme::*;
use eframe::egui::{self, Align, Align2, Color32, FontFamily, FontId, Layout, RichText, Sense, Stroke};
use serde_json::{json, Value};
use std::collections::{BTreeMap, HashMap};
use std::sync::mpsc::Receiver;
use std::time::{Duration, Instant};

const APP_TITLE: &str = "TTLX Studio · 智能练习助手";
const APP_VERSION: &str = "1.7.2";

#[derive(Clone, Copy, PartialEq, Eq)]
enum Tab {
    Overview,
    Smart,
    Ai,
    Mysql,
    Bank,
    Tools,
    Settings,
    About,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum ToolKind {
    Edge,
    Codec,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Pending {
    Status,
    Config,
    SaveConfig,
    TestAi,
    AiConfig,
    AiCalls,
    AiCallDetail,
    AiCallsClear,
    AiSiteSave,
    AiSiteDelete,
    AiSiteActivate,
    AiKeyAdd,
    AiKeyDelete,
    AiKeyActivate,
    AiModelAdd,
    AiModelDelete,
    AiModelActivate,
    AiModelsFetch,
    Bank,
    Rebuild,
    Runs,
    Questions,
    QuestionUpdate,
    QuestionsDelete,
    StorageInfo,
    WlksStatus,
    WlksRead,
    WlksGuide,
    WlksApply,
    WlksSql,
    WlksAi,
    WlksSolve,
    WlksAiApply,
    WlksVerify,
    WlksReport,
    GuardStart,
    GuardStop,
    CodecOpen,
    CodecEncode,
    Command(&'static str),
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum ToastKind {
    Info,
    Success,
    Warn,
    Error,
}

struct Toast {
    text: String,
    kind: ToastKind,
    at: Instant,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum LogLevel {
    Info,
    Success,
    Warn,
    Error,
}

#[derive(Clone)]
struct LogItem {
    level: LogLevel,
    text: String,
}

#[derive(Clone, Default)]
struct AiLive {
    call_id: String,
    purpose: String,
    site_name: String,
    model: String,
    started_at: String,
    started: Option<Instant>,
    preview: String,
    reasoning: String,
    content: String,
    prompt_tokens: u64,
    completion_tokens: u64,
    reasoning_tokens: u64,
    total_tokens: u64,
    cost: f64,
    usage_estimated: bool,
    first_token_ms: Option<u64>,
    latency_ms: u64,
    status: String,
    error: String,
    finish_reason: String,
}

#[derive(Clone, Default)]
struct Row {
    q: i64,
    stem: String,
    options: Vec<String>,
    status: String,
    answer: String,
    pick: String,
    option: String,
    source: String,
    explanation: String,
    mnemonic: String,
    reason: String,
    file: String,
    no_write: bool,
    verify: String,
    verify_msg: String,
}

pub struct TtlxApp {
    root: std::path::PathBuf,
    bridge: Option<AgentProcess>,
    rx: Option<Receiver<BridgeMsg>>,
    pending: HashMap<u64, Pending>,
    start_error: Option<String>,
    connected: bool,
    agent_version: String,
    tab: Tab,

    status: Option<AgentStatus>,
    bank: Option<BankData>,
    config: Option<Value>,
    runs: Vec<RunMeta>,
    last_refresh: Instant,
    last_runs_refresh: Instant,
    last_ai_refresh: Instant,

    // settings form
    cfg_provider: String,
    cfg_base_url: String,
    cfg_model: String,
    cfg_api_key: String,
    cfg_key_set: bool,
    cfg_key_hint: String,
    cfg_timeout: f64,
    cfg_total: i32,
    cfg_mode: String,
    cfg_auto: bool,
    ai_test: Option<Value>,
    testing_ai: bool,

    // smart answer workspace
    running: bool,
    run_id: Option<String>,
    mode: String,
    total: i32,
    auto_answer: bool,
    stage: String,
    progress: f32,
    progress_text: String,
    rows: BTreeMap<i64, Row>,
    selected_row: Option<i64>,
    smart_detail_tab: u8,
    logs: Vec<LogItem>,
    verify_result: Option<VerifyResult>,
    last_report: Option<String>,
    last_message: String,

    // bank browser
    bank_paper: usize,
    bank_q: usize,
    bank_search: String,
    bank_built_at: String,

    // flat question bank + WLKS MySQL practice
    questions: Vec<FlatQuestion>,
    questions_stats: QuestionsStats,
    bank_filter: String,
    bank_selected: Option<String>,
    bank_page: u32,
    bank_pages: u32,
    bank_filtered: u32,
    bank_last_query: String,
    bank_last_kind: String,
    bank_checked: std::collections::BTreeSet<String>,
    bank_editing: bool,
    bank_edit_answer: String,
    bank_edit_stem: String,
    bank_edit_options: String,
    bank_edit_explanation: String,
    bank_edit_mnemonic: String,
    bank_edit_error: String,
    bank_confirm_delete: Option<String>,
    bank_confirm_bulk: bool,
    bank_saving: bool,
    storage: Option<Value>,
    wlks_status: Option<WlksStatus>,
    wlks_question: Option<FlatQuestion>,
    wlks_guide: Option<WlksGuide>,
    wlks_loading: bool,
    wlks_auto_loaded: bool,
    wlks_apply_confirm: bool,
    wlks_applying: bool,
    wlks_apply_result: Option<WlksApplyResult>,
    wlks_sql: String,
    wlks_sql_output: Option<String>,
    wlks_sql_ok: bool,
    wlks_sql_running: bool,
    wlks_ai_running: bool,
    wlks_ai_started: Option<Instant>,
    wlks_ai_latency_ms: Option<u64>,
    wlks_ai_from_bank: bool,
    wlks_ai_markdown: String,
    wlks_ai_model: String,
    wlks_ai_plan_steps: usize,
    wlks_ai_apply_ready: bool,
    wlks_ai_apply_confirm: bool,
    wlks_ai_applying: bool,
    wlks_ai_apply_result: Option<WlksApplyResult>,
    wlks_error: String,
    mysql_scroll_reset: u8,
    wlks_history: bool,
    wlks_ai_steps: Vec<serde_json::Value>,
    wlks_verify_result: Option<WlksVerification>,
    wlks_report_path: Option<String>,
    wlks_report_markdown: String,
    wlks_report_running: bool,
    wlks_verifying: bool,
    wlks_one_click: bool,
    wlks_chain: bool,
    client_flags: ClientFlags,
    logo_tex: Option<egui::TextureHandle>,

    // AI monitor + site management
    ai_config: AiConfig,
    ai_calls: Vec<AiCallRecord>,
    ai_calls_total: u64,
    ai_stats: AiUsage,
    ai_live: Option<AiLive>,
    ai_selected_call: Option<String>,
    ai_call_detail: Option<AiCallRecord>,
    ai_detail_loading: bool,
    ai_calls_loading: bool,
    ai_clear_confirm: bool,
    ai_purpose_filter: String,
    ai_site_sel: String,
    ai_site_loaded: String,
    ai_site_name: String,
    ai_site_provider: String,
    ai_site_base_url: String,
    ai_site_temperature: f64,
    ai_site_timeout: f64,
    ai_site_stream: bool,
    ai_new_key_name: String,
    ai_new_key_value: String,
    ai_new_model_id: String,
    ai_new_model_name: String,
    ai_new_model_price_in: String,
    ai_new_model_price_out: String,
    ai_models_fetched: Vec<String>,
    ai_models_fetching: bool,
    ai_models_fetch_msg: String,
    ai_manage_msg: String,
    ai_confirm_delete_site: Option<String>,
    ai_creating_site: bool,
    ai_test_site_id: String,
    ai_tab: u8,

    // toolbox
    tool: ToolKind,
    guard: EdgeGuardStatus,
    guard_starting: bool,
    codec_path: String,
    codec_busy: bool,
    codec_loaded: bool,
    codec_kind: String,
    codec_source: String,
    codec_target: String,
    codec_edit_path: String,
    codec_count: u32,
    codec_capacity: Option<i64>,
    codec_version: Option<i64>,
    codec_type_name: String,
    codec_backup_edit: Option<String>,
    codec_text: String,
    codec_confirm: bool,
    codec_result: Option<CodecEncodeResult>,
    codec_error: String,
    startup_file: Option<std::path::PathBuf>,

    toast: Option<Toast>,
}

/// Decode the embedded logo PNG into an egui texture (256×256, transparent).
fn load_logo_texture(ctx: &egui::Context) -> Option<egui::TextureHandle> {
    let icon = eframe::icon_data::from_png_bytes(include_bytes!("../assets/logo-256.png")).ok()?;
    let image = egui::ColorImage::from_rgba_unmultiplied(
        [icon.width as usize, icon.height as usize],
        &icon.rgba,
    );
    Some(ctx.load_texture("ttlx-logo", image, egui::TextureOptions::LINEAR))
}

impl TtlxApp {
    pub fn new(cc: &eframe::CreationContext<'_>) -> Self {
        let mut app = Self::build(&cc.egui_ctx);
        let root = app.root.clone();
        app.push_log(LogLevel::Info, format!("工作目录：{}", root.display()));
        match spawn_agent(&root) {
            Ok((proc, rx)) => {
                app.bridge = Some(proc);
                app.rx = Some(rx);
                app.push_log(LogLevel::Info, "正在启动 Python AI Agent …");
            }
            Err(e) => {
                app.start_error = Some(e.clone());
                app.push_log(LogLevel::Error, e.clone());
                app.toast(ToastKind::Error, e);
            }
        }
        app
    }

    fn build(ctx: &egui::Context) -> Self {
        setup_fonts(ctx);
        setup_style(ctx);
        let root = find_project_root();
        let tab_name = std::env::var("TTLX_UI_TAB").unwrap_or_default().to_lowercase();
        let initial_tab = match tab_name.as_str() {
            "smart" => Tab::Smart,
            "ai" => Tab::Ai,
            "mysql" => Tab::Mysql,
            "bank" => Tab::Bank,
            "tools" => Tab::Tools,
            "settings" => Tab::Settings,
            "about" => Tab::About,
            _ => Tab::Overview,
        };
        let initial_tool = match std::env::var("TTLX_UI_TOOL").unwrap_or_default().to_lowercase().as_str() {
            "codec" => ToolKind::Codec,
            _ => ToolKind::Edge,
        };
        let startup_file = std::env::args().skip(1).map(std::path::PathBuf::from).find(|p| p.is_file());
        let (initial_tab, initial_tool) = if startup_file.is_some() {
            (Tab::Tools, ToolKind::Codec)
        } else {
            (initial_tab, initial_tool)
        };
        let app = Self {
            root: root.clone(),
            bridge: None,
            rx: None,
            pending: HashMap::new(),
            start_error: None,
            connected: false,
            agent_version: String::new(),
            tab: initial_tab,
            status: None,
            bank: None,
            config: None,
            runs: Vec::new(),
            last_refresh: Instant::now(),
            last_runs_refresh: Instant::now(),
            last_ai_refresh: Instant::now(),
            cfg_provider: "deepseek".into(),
            cfg_base_url: "https://api.deepseek.com/v1".into(),
            cfg_model: "deepseek-chat".into(),
            cfg_api_key: String::new(),
            cfg_key_set: false,
            cfg_key_hint: String::new(),
            cfg_timeout: 60.0,
            cfg_total: 70,
            cfg_mode: "bank_first".into(),
            cfg_auto: true,
            ai_test: None,
            testing_ai: false,
            running: false,
            run_id: None,
            mode: "bank_first".into(),
            total: 70,
            auto_answer: true,
            stage: "等待开始".into(),
            progress: 0.0,
            progress_text: "尚未运行".into(),
            rows: BTreeMap::new(),
            selected_row: None,
            smart_detail_tab: 0,
            logs: Vec::new(),
            verify_result: None,
            last_report: None,
            last_message: String::new(),
            bank_paper: 0,
            bank_q: 0,
            bank_search: String::new(),
            bank_built_at: String::new(),
            questions: Vec::new(),
            questions_stats: QuestionsStats::default(),
            bank_filter: "all".into(),
            bank_selected: None,
            bank_page: 1,
            bank_pages: 1,
            bank_filtered: 0,
            bank_last_query: String::new(),
            bank_last_kind: "all".into(),
            bank_checked: std::collections::BTreeSet::new(),
            bank_editing: false,
            bank_edit_answer: String::new(),
            bank_edit_stem: String::new(),
            bank_edit_options: String::new(),
            bank_edit_explanation: String::new(),
            bank_edit_mnemonic: String::new(),
            bank_edit_error: String::new(),
            bank_confirm_delete: None,
            bank_confirm_bulk: false,
            bank_saving: false,
            storage: None,
            wlks_status: None,
            wlks_question: None,
            wlks_guide: None,
            wlks_loading: false,
            wlks_auto_loaded: false,
            wlks_apply_confirm: false,
            wlks_applying: false,
            wlks_apply_result: None,
            wlks_sql: String::new(),
            wlks_sql_output: None,
            wlks_sql_ok: true,
            wlks_sql_running: false,
            wlks_ai_running: false,
            wlks_ai_started: None,
            wlks_ai_latency_ms: None,
            wlks_ai_from_bank: false,
            wlks_ai_markdown: String::new(),
            wlks_ai_model: String::new(),
            wlks_ai_plan_steps: 0,
            wlks_ai_apply_ready: false,
            wlks_ai_apply_confirm: false,
            wlks_ai_applying: false,
            wlks_ai_apply_result: None,
            wlks_error: String::new(),
            mysql_scroll_reset: 0,
            wlks_history: false,
            wlks_ai_steps: Vec::new(),
            wlks_verify_result: None,
            wlks_report_path: None,
            wlks_report_markdown: String::new(),
            wlks_report_running: false,
            wlks_verifying: false,
            wlks_one_click: false,
            wlks_chain: false,
            client_flags: ClientFlags::default(),
            logo_tex: load_logo_texture(ctx),
            ai_config: AiConfig::default(),
            ai_calls: Vec::new(),
            ai_calls_total: 0,
            ai_stats: AiUsage::default(),
            ai_live: None,
            ai_selected_call: None,
            ai_call_detail: None,
            ai_detail_loading: false,
            ai_calls_loading: false,
            ai_clear_confirm: false,
            ai_purpose_filter: "all".into(),
            ai_site_sel: String::new(),
            ai_site_loaded: String::new(),
            ai_site_name: String::new(),
            ai_site_provider: "custom".into(),
            ai_site_base_url: String::new(),
            ai_site_temperature: 0.1,
            ai_site_timeout: 60.0,
            ai_site_stream: true,
            ai_new_key_name: String::new(),
            ai_new_key_value: String::new(),
            ai_new_model_id: String::new(),
            ai_new_model_name: String::new(),
            ai_new_model_price_in: String::new(),
            ai_new_model_price_out: String::new(),
            ai_models_fetched: Vec::new(),
            ai_models_fetching: false,
            ai_models_fetch_msg: String::new(),
            ai_manage_msg: String::new(),
            ai_confirm_delete_site: None,
            ai_creating_site: false,
            ai_test_site_id: String::new(),
            ai_tab: 0,
            tool: initial_tool,
            guard: EdgeGuardStatus::default(),
            guard_starting: false,
            codec_path: String::new(),
            codec_busy: false,
            codec_loaded: false,
            codec_kind: String::new(),
            codec_source: String::new(),
            codec_target: String::new(),
            codec_edit_path: String::new(),
            codec_count: 0,
            codec_capacity: None,
            codec_version: None,
            codec_type_name: String::new(),
            codec_backup_edit: None,
            codec_text: String::new(),
            codec_confirm: false,
            codec_result: None,
            codec_error: String::new(),
            startup_file,
            toast: None,
        };
        app
    }

    // ------------------------------------------------------------------ plumbing
    fn push_log(&mut self, level: LogLevel, text: impl Into<String>) {
        let text = text.into();
        if text.trim().is_empty() {
            return;
        }
        self.logs.push(LogItem { level, text });
        if self.logs.len() > 600 {
            self.logs.drain(0..150);
        }
    }

    fn toast(&mut self, kind: ToastKind, text: impl Into<String>) {
        self.toast = Some(Toast { text: text.into(), kind, at: Instant::now() });
    }

    fn send(&mut self, cmd: &str, params: Value, kind: Pending) {
        let Some(bridge) = self.bridge.as_mut() else {
            let msg = self.start_error.clone().unwrap_or_else(|| "Python Agent 未启动".to_string());
            self.push_log(LogLevel::Error, msg.clone());
            self.toast(ToastKind::Error, msg);
            return;
        };
        match bridge.send(cmd, params) {
            Ok(id) => {
                self.pending.insert(id, kind);
            }
            Err(e) => {
                self.push_log(LogLevel::Error, e.clone());
                self.toast(ToastKind::Error, e);
            }
        }
    }

    fn refresh_status(&mut self) {
        self.last_refresh = Instant::now();
        self.send("status", json!({}), Pending::Status);
    }

    fn refresh_runs(&mut self) {
        self.last_runs_refresh = Instant::now();
        self.send("list_runs", json!({"limit": 30}), Pending::Runs);
    }

    fn request_all(&mut self) {
        self.send("status", json!({}), Pending::Status);
        self.send("get_config", json!({}), Pending::Config);
        self.send("get_bank", json!({}), Pending::Bank);
        self.send("get_questions", json!({"page": 1, "page_size": 100}), Pending::Questions);
        self.send("list_runs", json!({"limit": 30}), Pending::Runs);
        self.request_ai();
        self.last_refresh = Instant::now();
        self.last_runs_refresh = Instant::now();
    }

    fn request_ai(&mut self) {
        self.send("ai_config", json!({}), Pending::AiConfig);
        self.refresh_ai_calls();
    }

    fn refresh_ai_calls(&mut self) {
        if !self.connected {
            return;
        }
        self.last_ai_refresh = Instant::now();
        self.ai_calls_loading = true;
        let purpose = if self.ai_purpose_filter == "all" { String::new() } else { self.ai_purpose_filter.clone() };
        self.send("ai_calls", json!({"limit": 80, "offset": 0, "purpose": purpose}), Pending::AiCalls);
    }

    fn apply_ai_config(&mut self, cfg: AiConfig) {
        if cfg.sites.is_empty() && !self.ai_config.sites.is_empty() {
            return;
        }
        self.ai_config = cfg;
        if !self.ai_creating_site {
            let valid = self.ai_config.sites.iter().any(|s| s.id == self.ai_site_sel);
            if !valid {
                let active = self.ai_config.active_site.clone();
                self.ai_site_sel = if !active.is_empty() && self.ai_config.sites.iter().any(|s| s.id == active) {
                    active
                } else {
                    self.ai_config.sites.first().map(|s| s.id.clone()).unwrap_or_default()
                };
            }
            self.populate_site_form(false);
        }
        let active_id = self.ai_config.active_site.clone();
        if let Some(site) = self.ai_config.sites.iter().find(|s| s.id == active_id) {
            self.cfg_provider = site.provider.clone();
            self.cfg_base_url = site.base_url.clone();
            self.cfg_model = site.default_model.clone();
            self.cfg_timeout = if site.timeout > 0.0 { site.timeout } else { 60.0 };
            let active_key = site.keys.iter().find(|k| k.id == site.active_key).or_else(|| site.keys.first());
            self.cfg_key_set = active_key.map(|k| k.api_key_set).unwrap_or(false);
            self.cfg_key_hint = active_key.map(|k| k.api_key_hint.clone()).unwrap_or_default();
        }
    }

    fn populate_site_form(&mut self, force: bool) {
        if self.ai_creating_site {
            return;
        }
        if !force && self.ai_site_loaded == self.ai_site_sel {
            return;
        }
        let sid = self.ai_site_sel.clone();
        if let Some(site) = self.ai_config.sites.iter().find(|s| s.id == sid).cloned() {
            self.ai_site_name = site.name.clone();
            self.ai_site_provider = if site.provider.is_empty() { "custom".into() } else { site.provider.clone() };
            self.ai_site_base_url = site.base_url.clone();
            self.ai_site_temperature = site.temperature;
            self.ai_site_timeout = if site.timeout > 0.0 { site.timeout } else { 60.0 };
            self.ai_site_stream = site.stream;
            self.ai_site_loaded = site.id.clone();
            self.ai_models_fetched.clear();
            self.ai_models_fetch_msg.clear();
            self.ai_new_key_name.clear();
            self.ai_new_key_value.clear();
            self.ai_new_model_id.clear();
            self.ai_new_model_name.clear();
            self.ai_new_model_price_in.clear();
            self.ai_new_model_price_out.clear();
        }
    }

    fn test_ai_site(&mut self, site_id: &str) {
        if self.testing_ai {
            return;
        }
        let Some(site) = self.ai_config.sites.iter().find(|s| s.id == site_id).cloned() else {
            self.toast(ToastKind::Warn, "请先保存站点");
            return;
        };
        let editing = self.ai_site_sel == site_id;
        self.testing_ai = true;
        self.ai_test = None;
        self.ai_test_site_id = site_id.to_string();
        let mut settings = json!({
            "site_id": site.id,
            "provider": site.provider,
            "base_url": if editing && !self.ai_site_base_url.trim().is_empty() { self.ai_site_base_url.trim().to_string() } else { site.base_url.clone() },
            "model": site.default_model,
            "timeout": site.timeout,
            "max_retries": 0,
        });
        if editing && !self.ai_new_key_value.trim().is_empty() {
            settings["api_key"] = json!(self.ai_new_key_value.trim());
        }
        let base = settings["base_url"].as_str().unwrap_or("").to_string();
        self.push_log(LogLevel::Info, format!("正在测试 AI 接口 {} …", base));
        self.send("test_ai", json!({"settings": settings}), Pending::TestAi);
    }

    fn apply_config(&mut self, cfg: &Value) {
        if cfg.get("ai").is_some() {
            if let Ok(parsed) = serde_json::from_value::<AiConfig>(cfg["ai"].clone()) {
                self.apply_ai_config(parsed);
            }
        }
        let ai = &cfg["ai"];
        self.cfg_provider = ai["provider"].as_str().unwrap_or("deepseek").to_string();
        self.cfg_base_url = ai["base_url"].as_str().unwrap_or("https://api.deepseek.com/v1").to_string();
        self.cfg_model = ai["model"].as_str().unwrap_or("deepseek-chat").to_string();
        self.cfg_key_set = ai["api_key_set"].as_bool().unwrap_or(false);
        self.cfg_key_hint = ai["api_key_hint"].as_str().unwrap_or("").to_string();
        self.cfg_api_key.clear();
        self.cfg_timeout = ai["timeout"].as_f64().unwrap_or(60.0);
        self.cfg_total = cfg["client"]["default_total"].as_i64().unwrap_or(70) as i32;
        self.cfg_mode = cfg["agent"]["mode"].as_str().unwrap_or("bank_first").to_string();
        self.cfg_auto = cfg["agent"]["auto_answer"].as_bool().unwrap_or(true);
        // First load also seeds the workspace controls.
        if self.run_id.is_none() && !self.running {
            self.total = self.cfg_total;
            self.mode = self.cfg_mode.clone();
            self.auto_answer = self.cfg_auto;
        }
    }

    fn ensure_bank_selection(&mut self) {
        let Some(bank) = &self.bank else { return };
        if bank.papers.is_empty() {
            self.bank_paper = 0;
            self.bank_q = 0;
            return;
        }
        if self.bank_paper >= bank.papers.len() {
            self.bank_paper = 0;
            self.bank_q = 0;
        }
        let qlen = bank.papers[self.bank_paper].questions.len();
        if qlen == 0 {
            self.bank_q = 0;
        } else if self.bank_q >= qlen {
            self.bank_q = 0;
        }
    }

    fn poll_bridge(&mut self) {
        let mut msgs = Vec::new();
        if let Some(rx) = &self.rx {
            while let Ok(m) = rx.try_recv() {
                msgs.push(m);
            }
        }
        for m in msgs {
            match m {
                BridgeMsg::Json(v) => self.handle_message(v),
                BridgeMsg::Eof(reason) => {
                    if self.connected || self.bridge.is_some() {
                        self.connected = false;
                        self.running = false;
                        self.push_log(LogLevel::Error, format!("{}：{}", reason, self.start_error.clone().unwrap_or_default()));
                        self.toast(ToastKind::Error, "Python Agent 连接已断开");
                    }
                }
            }
        }
    }

    fn handle_message(&mut self, v: Value) {
        match v["type"].as_str().unwrap_or("") {
            "event" => {
                let ev = v["event"].as_str().unwrap_or("").to_string();
                let data = v.get("data").cloned().unwrap_or(Value::Null);
                self.handle_event(&ev, data);
            }
            "response" => {
                let id = v["id"].as_u64();
                let ok = v["ok"].as_bool().unwrap_or(false);
                let pending = id.and_then(|i| self.pending.remove(&i));
                if ok {
                    let data = v.get("data").cloned().unwrap_or(Value::Null);
                    if let Some(kind) = pending {
                        self.handle_response(kind, data);
                    }
                } else {
                    let msg = v["error"]["message"].as_str().unwrap_or("未知错误").to_string();
                    self.handle_error(pending, msg);
                }
            }
            _ => {}
        }
    }

    fn handle_error(&mut self, pending: Option<Pending>, msg: String) {
        // Reading MySQL questions is optional: neither WLKS nor TTLX being on
        // its exercise page is an expected state, not an error worth a toast.
        // The MySQL page already shows the message inline after an explicit
        // "读取当前题目" click.
        let client_unavailable = msg.contains("K_CLIENT")
            || msg.contains("TTStuentExam")
            || msg.contains("TTLX");
        let quiet_wlks_missing = matches!(pending, Some(Pending::WlksRead)) && client_unavailable;
        // These pending kinds write their own, more specific error line below;
        // avoid showing the same failure twice ("操作失败" + "WLKS 读取失败" /
        // "AI 解析失败").
        let has_own_error_log = matches!(pending, Some(Pending::WlksRead) | Some(Pending::WlksAi) | Some(Pending::WlksSolve) | Some(Pending::WlksAiApply));
        if !quiet_wlks_missing && !has_own_error_log {
            self.push_log(LogLevel::Error, format!("操作失败：{}", msg));
        }
        match pending {
            Some(Pending::AiCalls) | Some(Pending::AiCallDetail) | Some(Pending::AiModelsFetch) => {
                self.ai_calls_loading = false;
                self.ai_detail_loading = false;
                self.ai_models_fetching = false;
                self.ai_manage_msg = msg.clone();
                self.push_log(LogLevel::Warn, format!("AI 调用：{}", msg));
                self.toast(ToastKind::Error, msg);
            }
            Some(Pending::AiSiteSave) | Some(Pending::AiSiteDelete) | Some(Pending::AiSiteActivate)
            | Some(Pending::AiKeyAdd) | Some(Pending::AiKeyDelete) | Some(Pending::AiKeyActivate)
            | Some(Pending::AiModelAdd) | Some(Pending::AiModelDelete) | Some(Pending::AiModelActivate)
            | Some(Pending::AiCallsClear) => {
                self.ai_manage_msg = msg.clone();
                self.ai_models_fetching = false;
                self.push_log(LogLevel::Error, format!("AI 配置：{}", msg));
                self.toast(ToastKind::Error, msg);
            }
            Some(Pending::Command(_)) | Some(Pending::TestAi) | Some(Pending::Rebuild) | Some(Pending::SaveConfig) => {
                self.running = false;
                self.testing_ai = false;
                self.stage = "出错".into();
                self.toast(ToastKind::Error, msg);
            }
            Some(Pending::GuardStart) | Some(Pending::GuardStop) => {
                self.guard_starting = false;
                self.push_log(LogLevel::Error, format!("Edge 练习保护：{}", msg));
                self.toast(ToastKind::Error, msg);
            }
            Some(Pending::WlksStatus) => {
                self.push_log(LogLevel::Warn, format!("MySQL 状态：{}", msg));
            }
            Some(Pending::WlksRead) => {
                self.wlks_loading = false;
                self.wlks_one_click = false;
                self.wlks_error = msg.clone();
                // Never leave an old question / guide on screen after a failed read.
                self.wlks_question = None;
                self.wlks_guide = None;
                self.wlks_apply_confirm = false;
                self.wlks_apply_result = None;
                self.wlks_history = false;
                if client_unavailable {
                    // Expected when the optional MySQL client is not open;
                    // keep the message inline on the MySQL page only.
                    self.push_log(LogLevel::Warn, format!("MySQL 读取提示：{}", msg));
                } else {
                    self.push_log(LogLevel::Error, format!("MySQL 读取失败：{}", msg));
                    self.toast(ToastKind::Error, msg);
                }
            }
            Some(Pending::WlksGuide) => {
                self.wlks_loading = false;
                self.wlks_error = msg.clone();
                self.push_log(LogLevel::Warn, format!("参考解答：{}", msg));
            }
            Some(Pending::WlksApply) => {
                self.wlks_applying = false;
                self.wlks_apply_confirm = false;
                self.wlks_error = msg.clone();
                self.push_log(LogLevel::Error, format!("参考解答执行失败：{}", msg));
                self.toast(ToastKind::Error, msg);
            }
            Some(Pending::WlksSql) => {
                self.wlks_sql_running = false;
                self.wlks_sql_ok = false;
                self.wlks_sql_output = Some(format!("执行失败：{}", msg));
            }
            Some(Pending::WlksAi) => {
                self.wlks_ai_running = false;
                self.wlks_ai_started = None;
                self.wlks_ai_latency_ms = None;
                self.wlks_ai_from_bank = false;
                self.wlks_ai_apply_ready = false;
                self.wlks_ai_apply_confirm = false;
                self.wlks_ai_plan_steps = 0;
                self.wlks_error = msg.clone();
                self.push_log(LogLevel::Error, format!("AI 解析失败：{}", msg));
                self.toast(ToastKind::Error, msg);
            }
            Some(Pending::WlksSolve) => {
                self.wlks_chain = false;
                self.wlks_ai_running = false;
                self.wlks_ai_started = None;
                self.wlks_ai_latency_ms = None;
                self.wlks_ai_from_bank = false;
                self.wlks_ai_apply_ready = false;
                self.wlks_ai_apply_confirm = false;
                self.wlks_ai_plan_steps = 0;
                self.wlks_ai_steps.clear();
                self.wlks_one_click = false;
                self.wlks_error = msg.clone();
                self.push_log(LogLevel::Error, format!("MySQL 解题失败：{}", msg));
                self.toast(ToastKind::Error, msg);
            }
            Some(Pending::WlksAiApply) => {
                self.wlks_chain = false;
                self.wlks_ai_applying = false;
                self.wlks_ai_apply_confirm = false;
                self.wlks_error = msg.clone();
                self.push_log(LogLevel::Error, format!("AI 方案写入失败：{}", msg));
                self.toast(ToastKind::Error, msg);
            }
            Some(Pending::WlksVerify) => {
                self.wlks_chain = false;
                self.wlks_verifying = false;
                self.wlks_error = msg.clone();
                self.push_log(LogLevel::Warn, format!("回读校验：{}", msg));
                self.toast(ToastKind::Warn, msg);
            }
            Some(Pending::WlksReport) => {
                self.wlks_chain = false;
                self.wlks_report_running = false;
                self.wlks_error = msg.clone();
                self.push_log(LogLevel::Error, format!("生成报告失败：{}", msg));
                self.toast(ToastKind::Error, msg);
            }
            Some(Pending::QuestionUpdate) => {
                self.bank_saving = false;
                self.bank_edit_error = msg.clone();
                self.push_log(LogLevel::Warn, format!("题库保存失败：{}", msg));
                self.toast(ToastKind::Error, msg);
            }
            Some(Pending::QuestionsDelete) => {
                self.bank_saving = false;
                self.bank_confirm_delete = None;
                self.bank_confirm_bulk = false;
                self.push_log(LogLevel::Error, format!("题库删除失败：{}", msg));
                self.toast(ToastKind::Error, msg);
            }
            Some(Pending::CodecOpen) => {
                self.codec_busy = false;
                self.codec_error = msg.clone();
                self.codec_result = None;
                self.push_log(LogLevel::Error, format!("TTLX 配置工具：{}", msg));
                self.toast(ToastKind::Error, msg);
            }
            Some(Pending::CodecEncode) => {
                self.codec_busy = false;
                self.codec_confirm = false;
                self.codec_error = msg.clone();
                self.codec_result = None;
                self.push_log(LogLevel::Error, format!("TTLX 配置还原失败：{}", msg));
                self.toast(ToastKind::Error, msg);
            }
            _ => {
                if self.connected {
                    self.toast(ToastKind::Error, msg);
                }
            }
        }
    }

    fn handle_wlks_solution(&mut self, data: Value) {
        self.wlks_ai_running = false;
        self.wlks_ai_started = None;
        self.wlks_ai_latency_ms = data["latency_ms"].as_u64();
        self.wlks_ai_from_bank = data["from_bank"].as_bool().unwrap_or(false);
        self.wlks_ai_apply_ready = data["apply_ready"].as_bool().unwrap_or(false);
        self.wlks_ai_plan_steps = data["plan_steps"].as_u64().unwrap_or(0) as usize;
        self.wlks_ai_apply_confirm = false;
        self.wlks_ai_apply_result = None;
        self.wlks_verify_result = None;
        self.wlks_report_path = None;
        self.wlks_report_markdown.clear();
        self.wlks_ai_steps = data["steps"].as_array().cloned().unwrap_or_default();
        if let Some(md) = data["markdown"].as_str() {
            self.wlks_ai_markdown = md.to_string();
            self.wlks_ai_model = data["model"].as_str().unwrap_or("").to_string();
            let saved = data["answer_saved"].as_bool().unwrap_or(false);
            if let Some(err) = data["save_error"].as_str().filter(|s| !s.is_empty()) {
                self.push_log(LogLevel::Warn, format!("MySQL 解答未能保存到题库：{}", err));
            }
            if self.wlks_ai_apply_ready {
                if self.wlks_ai_from_bank {
                    self.push_log(LogLevel::Success, format!("已从题库载入保存的 MySQL 解答（{} 步），可直接离线套用", self.wlks_ai_plan_steps));
                } else if saved {
                    self.push_log(LogLevel::Success, format!("MySQL 解题完成，已生成 {} 步方案并保存到题库；下次相同题目可离线直接套用", self.wlks_ai_plan_steps));
                    self.toast(ToastKind::Success, "解题完成，已保存到题库");
                } else {
                    self.push_log(LogLevel::Success, format!("MySQL 解题完成，已生成可一键写入的 {} 步方案（未保存到题库）", self.wlks_ai_plan_steps));
                    self.toast(ToastKind::Success, "解题完成，可一键写入");
                }
            } else if !md.is_empty() {
                self.push_log(LogLevel::Info, "MySQL 解题完成，但当前没有可执行方案");
                self.toast(ToastKind::Info, "没有可执行方案");
            }
        }
        if self.wlks_one_click {
            self.wlks_one_click = false;
            if self.wlks_ai_apply_ready && self.auto_answer {
                self.wlks_chain = true;
                self.wlks_ai_apply_confirm = true;
                self.wlks_ai_do_apply();
            } else if self.wlks_ai_apply_ready {
                self.wlks_ai_apply_confirm = true;
            }
        }
    }

    fn handle_response(&mut self, kind: Pending, data: Value) {
        match kind {
            Pending::Status => {
                if let Ok(st) = serde_json::from_value::<AgentStatus>(data) {
                    self.guard = st.edge_guard.clone();
                    self.client_flags = st.clients.clone();
                    self.status = Some(st);
                }
            }
            Pending::Config => {
                self.apply_config(&data);
                self.config = Some(data);
            }
            Pending::SaveConfig => {
                self.apply_config(&data);
                self.config = Some(data);
                self.push_log(LogLevel::Success, "设置已保存");
                self.toast(ToastKind::Success, "设置已保存");
                self.refresh_status();
            }
            Pending::TestAi => {
                self.testing_ai = false;
                let ok = data["ok"].as_bool().unwrap_or(false);
                if ok {
                    let reply = data["reply"].as_str().unwrap_or("");
                    let ms = data["latency_ms"].as_i64().unwrap_or(0);
                    let model = data["model"].as_str().unwrap_or("");
                    let tokens = data["total_tokens"].as_u64().unwrap_or(0);
                    self.push_log(LogLevel::Success, format!("AI 连接成功 · {} · {} ms · {} tokens · 回复 {}", model, ms, tokens, reply));
                    self.toast(ToastKind::Success, format!("AI 连接成功（{} ms · {} tokens）", ms, tokens));
                } else {
                    let err = data["error"].as_str().unwrap_or("连接失败").to_string();
                    self.push_log(LogLevel::Error, format!("AI 连接失败：{}", err));
                    self.toast(ToastKind::Error, err);
                }
                self.ai_test = Some(data);
            }
            Pending::AiConfig => {
                let ai_val = data.get("ai").cloned().unwrap_or(data);
                if let Ok(parsed) = serde_json::from_value::<AiConfig>(ai_val) {
                    self.apply_ai_config(parsed);
                }
            }
            Pending::AiCalls => {
                self.ai_calls_loading = false;
                if let Ok(res) = serde_json::from_value::<AiCallsResponse>(data) {
                    self.ai_calls = res.items;
                    self.ai_calls_total = res.total;
                    self.ai_stats = res.stats;
                    let still_there = self.ai_selected_call.as_ref().map(|id| self.ai_calls.iter().any(|c| &c.call_id == id)).unwrap_or(false);
                    if !still_there && self.ai_live.is_none() {
                        self.ai_selected_call = self.ai_calls.first().map(|c| c.call_id.clone());
                        self.ai_call_detail = None;
                        if let Some(id) = self.ai_selected_call.clone() {
                            self.ai_detail_loading = true;
                            self.send("ai_call_detail", json!({"call_id": id}), Pending::AiCallDetail);
                        }
                    }
                }
            }
            Pending::AiCallDetail => {
                self.ai_detail_loading = false;
                if let Ok(rec) = serde_json::from_value::<AiCallRecord>(data) {
                    self.ai_call_detail = Some(rec);
                }
            }
            Pending::AiCallsClear => {
                self.ai_clear_confirm = false;
                self.ai_calls.clear();
                self.ai_calls_total = 0;
                self.ai_call_detail = None;
                self.ai_selected_call = None;
                self.ai_live = None;
                if let Some(st) = data.get("stats").cloned() {
                    if let Ok(u) = serde_json::from_value::<AiUsage>(st) {
                        self.ai_stats = u;
                    }
                }
                let removed = data["removed"].as_u64().unwrap_or(0);
                self.ai_manage_msg = format!("已清空 {} 条 AI 调用记录", removed);
                self.toast(ToastKind::Success, format!("已清空 {} 条 AI 调用记录", removed));
                self.push_log(LogLevel::Info, format!("AI 调用历史已清空（{} 条）", removed));
            }
            Pending::AiSiteSave => {
                let was_new = self.ai_creating_site;
                self.ai_creating_site = false;
                let ai_val = data.get("ai").cloned().unwrap_or(data);
                if let Ok(parsed) = serde_json::from_value::<AiConfig>(ai_val) {
                    if was_new {
                        if let Some(last) = parsed.sites.last() {
                            self.ai_site_sel = last.id.clone();
                        }
                    }
                    self.apply_ai_config(parsed);
                    self.populate_site_form(true);
                }
                self.ai_manage_msg = "站点已保存".into();
                self.toast(ToastKind::Success, "AI 站点已保存");
                self.refresh_status();
            }
            Pending::AiSiteDelete => {
                let ai_val = data.get("ai").cloned().unwrap_or(data);
                if let Ok(parsed) = serde_json::from_value::<AiConfig>(ai_val) {
                    self.apply_ai_config(parsed);
                    self.populate_site_form(true);
                }
                self.ai_confirm_delete_site = None;
                self.ai_manage_msg = "站点已删除".into();
                self.toast(ToastKind::Success, "AI 站点已删除");
                self.refresh_status();
            }
            Pending::AiSiteActivate => {
                let ai_val = data.get("ai").cloned().unwrap_or(data);
                if let Ok(parsed) = serde_json::from_value::<AiConfig>(ai_val) {
                    self.apply_ai_config(parsed);
                    self.populate_site_form(true);
                }
                self.ai_manage_msg = "已切换当前 AI 站点".into();
                self.toast(ToastKind::Success, "已切换当前 AI 站点");
                self.refresh_status();
            }
            Pending::AiKeyAdd | Pending::AiKeyDelete | Pending::AiKeyActivate => {
                let ai_val = data.get("ai").cloned().unwrap_or(data);
                if let Ok(parsed) = serde_json::from_value::<AiConfig>(ai_val) {
                    self.apply_ai_config(parsed);
                }
                if matches!(kind, Pending::AiKeyAdd) {
                    self.ai_new_key_name.clear();
                    self.ai_new_key_value.clear();
                }
                self.ai_manage_msg = "API Key 已更新".into();
                self.toast(ToastKind::Success, "API Key 已更新");
                self.refresh_status();
            }
            Pending::AiModelAdd | Pending::AiModelDelete | Pending::AiModelActivate => {
                let ai_val = data.get("ai").cloned().unwrap_or(data);
                if let Ok(parsed) = serde_json::from_value::<AiConfig>(ai_val) {
                    self.apply_ai_config(parsed);
                }
                if matches!(kind, Pending::AiModelAdd) {
                    self.ai_new_model_id.clear();
                    self.ai_new_model_name.clear();
                    self.ai_new_model_price_in.clear();
                    self.ai_new_model_price_out.clear();
                }
                self.ai_manage_msg = "模型列表已更新".into();
                self.toast(ToastKind::Success, "模型列表已更新");
                self.refresh_status();
            }
            Pending::AiModelsFetch => {
                self.ai_models_fetching = false;
                if let Some(cfg) = data.get("config").cloned() {
                    if let Ok(parsed) = serde_json::from_value::<AiConfig>(cfg) {
                        self.apply_ai_config(parsed);
                    }
                }
                self.ai_models_fetched = data["models"].as_array().map(|a| a.iter().filter_map(|x| x.as_str().map(|s| s.to_string())).collect()).unwrap_or_default();
                let count = data["count"].as_u64().unwrap_or(0);
                let added = data["added"].as_u64().unwrap_or(0);
                self.ai_models_fetch_msg = format!("已从站点获取 {} 个模型，新增 {} 个到列表", count, added);
                self.ai_manage_msg = self.ai_models_fetch_msg.clone();
                self.toast(ToastKind::Success, self.ai_models_fetch_msg.clone());
                self.push_log(LogLevel::Success, format!("获取模型列表成功：{} 个（新增 {}）", count, added));
                self.refresh_status();
            }
            Pending::Bank => {
                if let Ok(bank) = serde_json::from_value::<BankData>(data) {
                    self.bank_built_at = bank.built_at.clone().unwrap_or_default();
                    self.bank = Some(bank);
                    self.ensure_bank_selection();
                }
            }
            Pending::Rebuild => {
                if let Ok(bank) = serde_json::from_value::<BankData>(data) {
                    self.bank_built_at = bank.built_at.clone().unwrap_or_default();
                    self.bank = Some(bank);
                    self.bank_paper = 0;
                    self.bank_q = 0;
                }
                self.send("get_bank", json!({}), Pending::Bank);
                self.bank_request();
                self.toast(ToastKind::Success, "题库已从历史练习记录重建");
                self.push_log(LogLevel::Success, "题库重建完成");
                self.refresh_status();
            }
            Pending::Runs => {
                if let Ok(runs) = serde_json::from_value::<Vec<RunMeta>>(data) {
                    self.runs = runs;
                }
            }
            Pending::GuardStart => {
                self.guard_starting = false;
                if let Ok(g) = serde_json::from_value::<EdgeGuardStatus>(data) {
                    let active = g.active;
                    self.guard = g.clone();
                    if let Some(st) = self.status.as_mut() {
                        st.edge_guard = g;
                    }
                    if active {
                        self.push_log(LogLevel::Success, "Edge 练习保护已启动：练习客户端已暂停，关闭 Edge 后自动恢复");
                        self.toast(ToastKind::Success, "Edge 练习保护已启动");
                    }
                }
            }
            Pending::GuardStop => {
                self.guard_starting = false;
                if let Ok(g) = serde_json::from_value::<EdgeGuardStatus>(data) {
                    self.guard = g.clone();
                    if let Some(st) = self.status.as_mut() {
                        st.edge_guard = g;
                    }
                    self.push_log(LogLevel::Info, "Edge 练习保护已结束，练习客户端已恢复");
                    self.toast(ToastKind::Info, "保护已结束，练习客户端已恢复");
                    self.refresh_status();
                }
            }
            Pending::Questions => {
                if let Ok(res) = serde_json::from_value::<FlatQuestionsResponse>(data) {
                    self.questions = res.items;
                    self.questions_stats = res.stats;
                    self.bank_page = res.page.max(1);
                    self.bank_pages = res.pages.max(1);
                    self.bank_filtered = if res.total > 0 { res.total } else { self.questions_stats.total };
                    if self.bank_selected.as_ref().map(|id| !self.questions.iter().any(|q| &q.id == id)).unwrap_or(true) {
                        self.bank_selected = self.questions.first().map(|q| q.id.clone());
                    }
                    // Drop checked ids that are no longer on the current page.
                    let visible: std::collections::BTreeSet<String> = self.questions.iter().map(|q| q.id.clone()).collect();
                    self.bank_checked.retain(|id| visible.contains(id));
                    // Collected practical questions stay in the bank; the workspace only shows
                    // a question that was actually read from the running WLKS client.
                }
            }
            Pending::QuestionUpdate => {
                self.bank_saving = false;
                if let Ok(res) = serde_json::from_value::<QuestionUpdateResponse>(data) {
                    self.questions_stats = res.stats;
                    if res.ok {
                        self.bank_editing = false;
                        self.bank_edit_error.clear();
                        if let Some(q) = res.question {
                            if let Some(slot) = self.questions.iter_mut().find(|x| x.id == q.id) {
                                *slot = q;
                            }
                        }
                        self.toast(ToastKind::Success, "题目已保存");
                        self.push_log(LogLevel::Success, "题库修改已保存到 SQLite");
                    }
                }
            }
            Pending::QuestionsDelete => {
                self.bank_saving = false;
                if let Ok(res) = serde_json::from_value::<QuestionsDeleteResponse>(data) {
                    self.questions_stats = res.stats;
                    if res.ok {
                        self.bank_checked.clear();
                        self.bank_confirm_delete = None;
                        self.bank_confirm_bulk = false;
                        self.bank_editing = false;
                        self.toast(ToastKind::Success, format!("已删除 {} 道题", res.deleted));
                        self.push_log(LogLevel::Info, format!("已从题库删除 {} 道题", res.deleted));
                        self.bank_request();
                    }
                }
            }
            Pending::StorageInfo => {
                self.storage = Some(data);
            }
            Pending::WlksStatus => {
                if let Ok(st) = serde_json::from_value::<WlksStatus>(data) {
                    self.client_flags.ttlx_running = st.ttlx_running;
                    self.client_flags.wlks_running = st.wlks_running;
                    if let Some(c) = st.mysql_clients.iter().find(|c| c.kind == "ttlx") {
                        self.client_flags.ttlx_pid = c.pid;
                        self.client_flags.ttlx_name = c.name.clone();
                    }
                    if let Some(c) = st.mysql_clients.iter().find(|c| c.kind == "wlks") {
                        self.client_flags.wlks_pid = c.pid;
                        self.client_flags.wlks_name = c.name.clone();
                    }
                    self.wlks_status = Some(st);
                }
            }
            Pending::WlksRead => {
                self.wlks_loading = false;
                match serde_json::from_value::<FlatQuestion>(data) {
                    Ok(q) => {
                        self.wlks_error.clear();
                        self.wlks_apply_result = None;
                        self.wlks_apply_confirm = false;
                        self.wlks_ai_markdown.clear();
                        self.wlks_ai_model.clear();
                        self.wlks_ai_latency_ms = None;
                        self.wlks_ai_plan_steps = 0;
                        self.wlks_ai_apply_ready = false;
                        self.wlks_ai_apply_confirm = false;
                        self.wlks_ai_apply_result = None;
                        self.wlks_ai_from_bank = false;
                        self.wlks_ai_steps.clear();
                        self.wlks_verify_result = None;
                        self.wlks_report_path = None;
                        self.wlks_report_markdown.clear();
                        let qid = q.id.clone();
                        let title = q.title.clone();
                        let tasks = q.tasks.len();
                        let source = q.sources.last().cloned().unwrap_or_else(|| "MySQL 客户端".to_string());
                        let cached = self.load_saved_mysql_answer(&q);
                        self.wlks_question = Some(q);
                        self.mysql_scroll_reset = 16;
                        self.wlks_history = false;
                        self.push_log(LogLevel::Success, format!("已从 {} 收集 MySQL 实操题：{}（{} 项任务）", source, title, tasks));
                        if cached {
                            self.push_log(LogLevel::Success, format!("已从题库载入保存的 MySQL 解答（{} 步），可直接离线套用，无需重新调用 AI", self.wlks_ai_plan_steps));
                            self.toast(ToastKind::Success, format!("已读取当前题目并载入题库答案（{} 项任务）", tasks));
                        } else {
                            self.toast(ToastKind::Success, format!("已读取并收集当前题目（{} 项任务）", tasks));
                        }
                        self.bank_request();
                        self.send("wlks_status", json!({}), Pending::WlksStatus);
                        if self.wlks_one_click {
                            self.wlks_solve_begin();
                        }
                    }
                    Err(e) => {
                        self.wlks_error = format!("解析题目数据失败：{}", e);
                    }
                }
            }
            Pending::WlksGuide => {
                self.wlks_loading = false;
                if let Ok(g) = serde_json::from_value::<WlksGuide>(data) {
                    if !g.available && !g.message.is_empty() {
                        self.push_log(LogLevel::Info, g.message.clone());
                    }
                    self.wlks_guide = Some(g);
                }
            }
            Pending::WlksApply => {
                self.wlks_applying = false;
                self.wlks_apply_confirm = false;
                if let Ok(res) = serde_json::from_value::<WlksApplyResult>(data) {
                    let ok = res.ok;
                    let msg = res.message.clone();
                    self.wlks_apply_result = Some(res);
                    if ok {
                        self.push_log(LogLevel::Success, format!("MySQL 参考解答已应用：{}", msg));
                        self.toast(ToastKind::Success, msg);
                    } else {
                        self.push_log(LogLevel::Warn, format!("MySQL 参考解答校验未全部通过：{}", msg));
                        self.toast(ToastKind::Warn, msg);
                    }
                    self.send("wlks_status", json!({}), Pending::WlksStatus);
                }
            }
            Pending::WlksSql => {
                self.wlks_sql_running = false;
                self.wlks_sql_ok = true;
                let kind = data["kind"].as_str().unwrap_or("");
                if kind == "result" {
                    let cols: Vec<String> = data["columns"].as_array().map(|a| a.iter().map(|v| v.as_str().unwrap_or("").to_string()).collect()).unwrap_or_default();
                    let rows = data["rows"].as_array().cloned().unwrap_or_default();
                    let mut out = String::new();
                    out.push_str(&cols.join("  |  "));
                    out.push('\n');
                    out.push_str(&"-".repeat(cols.join("  |  ").chars().count().min(80)));
                    out.push('\n');
                    for row in rows.iter().take(120) {
                        let cells: Vec<String> = row.as_array().map(|a| a.iter().map(|v| match v { Value::String(s) => s.clone(), other => other.to_string() }).collect()).unwrap_or_default();
                        out.push_str(&cells.join("  |  "));
                        out.push('\n');
                    }
                    out.push_str(&format!("\n共 {} 行{}", data["rowcount"].as_u64().unwrap_or(0), if data["truncated"].as_bool().unwrap_or(false) { "（仅显示前 300 行）" } else { "" }));
                    self.wlks_sql_output = Some(out);
                } else {
                    self.wlks_sql_output = Some(format!("执行成功 · 影响 {} 行{}", data["rowcount"].as_i64().unwrap_or(0), data["lastrowid"].as_i64().filter(|v| *v > 0).map(|v| format!(" · last insert id = {}", v)).unwrap_or_default()));
                }
                self.send("wlks_status", json!({}), Pending::WlksStatus);
            }
            Pending::WlksAi | Pending::WlksSolve => {
                self.handle_wlks_solution(data);
            }
            Pending::WlksAiApply => {
                self.wlks_ai_applying = false;
                self.wlks_ai_apply_confirm = false;
                if let Ok(res) = serde_json::from_value::<WlksApplyResult>(data) {
                    let ok = res.ok;
                    let msg = res.message.clone();
                    self.wlks_ai_apply_result = Some(res);
                    if ok {
                        self.push_log(LogLevel::Success, format!("AI 方案已写入：{}", msg));
                        self.toast(ToastKind::Success, msg);
                    } else {
                        self.push_log(LogLevel::Warn, format!("AI 方案写入未完全成功：{}", msg));
                        self.toast(ToastKind::Warn, msg);
                    }
                    self.send("wlks_status", json!({}), Pending::WlksStatus);
                    if self.wlks_chain {
                        if ok {
                            self.wlks_verify();
                        } else {
                            self.wlks_chain = false;
                        }
                    }
                }
            }
            Pending::WlksVerify => {
                self.wlks_verifying = false;
                if let Ok(v) = serde_json::from_value::<WlksVerification>(data) {
                    let ok = v.ok;
                    let msg = v.message.clone();
                    self.wlks_verify_result = Some(v);
                    if ok {
                        self.push_log(LogLevel::Success, format!("MySQL 回读校验：{}", msg));
                        self.toast(ToastKind::Success, msg);
                    } else {
                        self.push_log(LogLevel::Warn, format!("MySQL 回读校验：{}", msg));
                        self.toast(ToastKind::Warn, msg);
                    }
                    if self.wlks_chain {
                        self.wlks_report();
                    }
                }
            }
            Pending::WlksReport => {
                self.wlks_report_running = false;
                let path = data["path"].as_str().unwrap_or("").to_string();
                let md = data["markdown"].as_str().unwrap_or("").to_string();
                self.wlks_report_markdown = md;
                if !path.is_empty() {
                    self.wlks_report_path = Some(path.clone());
                    self.push_log(LogLevel::Success, format!("MySQL 实操报告已生成：{}", path));
                    if self.wlks_chain {
                        self.wlks_chain = false;
                        self.toast(ToastKind::Success, "一键智能答题完成：已写入、回读校验并生成报告");
                    } else {
                        self.toast(ToastKind::Success, "MySQL 实操报告已生成");
                    }
                }
                self.wlks_chain = false;
            }
            Pending::CodecOpen => {
                self.codec_busy = false;
                match serde_json::from_value::<CodecOpenResult>(data) {
                    Ok(res) => {
                        self.codec_loaded = true;
                        self.codec_error.clear();
                        self.codec_confirm = false;
                        self.codec_result = None;
                        self.codec_kind = res.kind.clone();
                        self.codec_source = res.source.clone();
                        self.codec_target = res.target.clone();
                        self.codec_edit_path = res.edit_path.clone();
                        self.codec_count = res.count;
                        self.codec_capacity = res.capacity;
                        self.codec_version = res.version;
                        self.codec_type_name = res.type_name.clone().unwrap_or_default();
                        self.codec_backup_edit = res.backup_edit.clone();
                        self.codec_text = res.text.clone();
                        self.codec_path = res.source.clone();
                        if res.kind == "encoded" {
                            self.push_log(LogLevel::Success, format!("已解码 TTLX 配置 {} 项 → {}", res.count, res.edit_path));
                            self.toast(ToastKind::Success, format!("解码成功：{} 项，可在下方编辑后还原", res.count));
                        } else {
                            self.push_log(LogLevel::Info, format!("已载入可编辑文本 {}（{} 项），可还原写回 {}", res.source, res.count, res.target));
                            self.toast(ToastKind::Info, "已载入编辑文本，点击「还原并写回」即可生成原格式");
                        }
                    }
                    Err(e) => {
                        self.codec_error = format!("解析解码结果失败: {}", e);
                    }
                }
            }
            Pending::CodecEncode => {
                self.codec_busy = false;
                self.codec_confirm = false;
                match serde_json::from_value::<CodecEncodeResult>(data) {
                    Ok(res) => {
                        self.codec_error.clear();
                        if let Some(cap) = res.capacity {
                            self.codec_capacity = Some(cap);
                        }
                        if let Some(ver) = res.version {
                            self.codec_version = Some(ver);
                        }
                        self.codec_count = res.count;
                        self.push_log(LogLevel::Success, format!("TTLX 配置已写回 {}：{}", res.target, res.message));
                        self.toast(ToastKind::Success, format!("还原成功：{}", res.message));
                        self.codec_result = Some(res);
                    }
                    Err(e) => {
                        self.codec_error = format!("解析还原结果失败: {}", e);
                    }
                }
            }
            Pending::Command(name) => self.handle_command_response(name, data),
        }
    }

    fn handle_command_response(&mut self, name: &'static str, data: Value) {
        self.running = false;
        match name {
            "run" => {
                if let Some(id) = data["run_id"].as_str() {
                    self.run_id = Some(id.to_string());
                }
                if let Some(path) = data["report_path"].as_str() {
                    self.last_report = Some(path.to_string());
                }
                if let Some(v) = data.get("verify") {
                    if let Ok(vr) = serde_json::from_value::<VerifyResult>(v.clone()) {
                        self.verify_result = Some(vr);
                    }
                }
            }
            "scan" => {
                if let Some(id) = data["run_id"].as_str() {
                    self.run_id = Some(id.to_string());
                }
                let valid = data["valid"].as_u64().unwrap_or(0);
                self.stage = "扫描完成".into();
                self.toast(ToastKind::Success, format!("扫描完成：{} 道选择题", valid));
            }
            "solve" => {
                if let Some(id) = data["run_id"].as_str() {
                    self.run_id = Some(id.to_string());
                }
                let ready = data["ready_to_answer"].as_bool().unwrap_or(false);
                let st = &data["stats"];
                let text = format!("解题完成：题库 {} · AI {} · 未解 {}", st["bank"], st["ai"], st["unsolved"]);
                self.stage = if ready { "解题完成".into() } else { "有题目未解出".into() };
                if ready {
                    self.toast(ToastKind::Success, text.clone());
                } else {
                    self.toast(ToastKind::Warn, text.clone());
                }
                self.push_log(if ready { LogLevel::Success } else { LogLevel::Warn }, text);
            }
            "answer" => {
                if let Some(v) = data.get("verify") {
                    if let Ok(vr) = serde_json::from_value::<VerifyResult>(v.clone()) {
                        self.apply_verify(&vr);
                        let ok = vr.ok;
                        let msg = vr.message.clone();
                        if ok {
                            self.toast(ToastKind::Success, msg);
                        } else {
                            self.toast(ToastKind::Warn, msg);
                        }
                    }
                }
            }
            "verify" => {
                if let Ok(vr) = serde_json::from_value::<VerifyResult>(data) {
                    self.apply_verify(&vr);
                    let ok = vr.ok;
                    let msg = vr.message.clone();
                    self.toast(if ok { ToastKind::Success } else { ToastKind::Warn }, msg);
                }
            }
            "report" => {
                if let Some(path) = data["path"].as_str() {
                    self.last_report = Some(path.to_string());
                    self.toast(ToastKind::Success, format!("报告已生成：{}", path));
                }
            }
            _ => {}
        }
        self.refresh_status();
        self.refresh_runs();
    }

    fn apply_verify(&mut self, vr: &VerifyResult) {
        self.verify_result = Some(vr.clone());
        self.progress = 1.0;
        for s in &vr.statuses {
            if let Some(row) = self.rows.get_mut(&s.q) {
                row.verify = s.status.clone();
                row.verify_msg = s.message.clone();
            }
        }
        self.push_log(if vr.ok { LogLevel::Success } else { LogLevel::Warn }, format!("落盘校验：{}", vr.message));
    }

    fn handle_event(&mut self, ev: &str, data: Value) {
        match ev {
            "ready" => {
                self.connected = true;
                self.agent_version = data["version"].as_str().unwrap_or("").to_string();
                self.push_log(LogLevel::Success, format!("Python Agent 已就绪 · v{} · PID {}", self.agent_version, data["pid"]));
                self.request_all();
                if let Some(path) = self.startup_file.take() {
                    self.handle_dropped_file(path);
                }
            }
            "bridge_log" => {
                if let Some(m) = data["message"].as_str() {
                    self.push_log(LogLevel::Warn, m.to_string());
                }
            }
            "questions_updated" => {
                // AI-solved questions are persisted to the local bank by the
                // Python agent. Reload it immediately so the bank page reflects
                // new entries without restarting the desktop app.
                self.bank_request();
            }
            "stage" => {
                let stage = data["stage"].as_str().unwrap_or("");
                let status = data["status"].as_str().unwrap_or("");
                if status == "started" {
                    self.stage = match stage {
                        "scan" => "扫描题目",
                        "solve" => "AI 解题",
                        "answer" => "写入客户端",
                        _ => "运行中",
                    }
                    .into();
                } else if status == "finished" {
                    match stage {
                        "scan" => {
                            self.stage = "扫描完成".into();
                            self.progress = self.progress.max(0.30);
                            let valid = data["valid"].as_u64().unwrap_or(0);
                            self.push_log(LogLevel::Info, format!("扫描完成：有效选择题 {} 道", valid));
                        }
                        "solve" => {
                            self.stage = "解题完成".into();
                            self.progress = self.progress.max(0.70);
                            let st = &data["stats"];
                            self.push_log(LogLevel::Info, format!("解题完成：题库 {} 题，AI {} 题，未解 {} 题", st["bank"], st["ai"], st["unsolved"]));
                            let added = data["questions_added"].as_u64().unwrap_or(0);
                            let updated = data["questions_updated"].as_u64().unwrap_or(0);
                            if added > 0 {
                                self.push_log(LogLevel::Success, format!("已自动收录 {} 道 AI 新题到题库", added));
                                self.toast(ToastKind::Success, format!("已自动收录 {} 道新题到题库", added));
                            } else if updated > 0 {
                                self.push_log(LogLevel::Info, format!("已更新题库中 {} 条 AI 答案", updated));
                            }
                        }
                        "answer" => {
                            self.stage = "作答完成".into();
                            self.progress = self.progress.max(0.95);
                            let clicked = data["clicked"].as_u64().unwrap_or(0);
                            let failed = data["failed"].as_u64().unwrap_or(0);
                            self.push_log(LogLevel::Info, format!("作答完成：点击 {} 题，异常 {} 项", clicked, failed));
                        }
                        _ => {}
                    }
                }
            }
            "run_started" => {
                self.running = true;
                self.run_id = data["run_id"].as_str().map(|s| s.to_string());
                self.stage = "准备中".into();
                self.progress = 0.0;
                self.progress_text = "准备开始".into();
                self.rows.clear();
                self.selected_row = None;
                self.verify_result = None;
                self.last_report = None;
                self.last_message.clear();
                self.push_log(LogLevel::Info, format!("开始运行 {} · 模式 {} · 题量上限 {}", data["run_id"].as_str().unwrap_or(""), data["mode"].as_str().unwrap_or(""), data["total"]));
            }
            "scan_progress" => {
                let q = data["q"].as_i64().unwrap_or(0);
                let total = data["total"].as_i64().unwrap_or(1).max(1);
                let status = data["status"].as_str().unwrap_or("");
                self.stage = "扫描题目".into();
                self.progress = (q as f32 / total as f32) * 0.30;
                self.progress_text = format!("扫描 {}/{} · 已发现 {} 道选择题", q, total, self.rows.len());
                if status == "OK" || status == "UNSETTLED" {
                    let options: Vec<String> = data["options"].as_array().map(|a| a.iter().filter_map(|x| x.as_str().map(|s| s.to_string())).collect()).unwrap_or_default();
                    let row = self.rows.entry(q).or_default();
                    row.q = q;
                    row.stem = data["text"].as_str().unwrap_or("").to_string();
                    row.options = options;
                    row.status = if status == "OK" { "已扫描".into() } else { "界面未稳定".into() };
                    if self.selected_row.is_none() {
                        self.selected_row = Some(q);
                    }
                } else if status == "NO_FOCUS" || status == "NUMBER_NOT_FOUND" {
                    self.push_log(LogLevel::Warn, format!("第 {} 题：{}", q, if status == "NO_FOCUS" { "窗口未获得焦点" } else { "未找到题号格" }));
                }
            }
            "solve_progress" => {
                let q = data["q"].as_i64().unwrap_or(0);
                let total = data["total"].as_i64().unwrap_or(1).max(1);
                self.stage = "AI 解题".into();
                let processed = self.rows.values().filter(|r| r.status == "已解出" || r.status == "未解出").count() + 1;
                let done = processed.min(total as usize);
                self.progress = 0.30 + (done as f32 / total as f32) * 0.40;
                self.progress_text = format!("解题 {}/{} · 题库命中 {} · AI {}", done, total, self.rows.values().filter(|r| r.source == "bank").count(), self.rows.values().filter(|r| r.source.starts_with("ai")).count());
                let row = self.rows.entry(q).or_default();
                row.q = q;
                if row.stem.is_empty() {
                    row.stem = data["stem"].as_str().unwrap_or("").to_string();
                }
                if data["status"].as_str() == Some("solved") {
                    row.status = "已解出".into();
                    row.answer = data["answer"].as_str().unwrap_or("").to_string();
                    row.pick = data["pick"].as_str().unwrap_or("").to_string();
                    row.option = data["option"].as_str().unwrap_or("").to_string();
                    row.source = data["source"].as_str().unwrap_or("").to_string();
                    row.explanation = data["explanation"].as_str().unwrap_or("").to_string();
                    row.mnemonic = data["mnemonic"].as_str().unwrap_or("").to_string();
                    row.reason.clear();
                } else {
                    row.status = "未解出".into();
                    row.reason = data["reason"].as_str().unwrap_or("").to_string();
                    row.source = "none".into();
                }
                if self.selected_row.is_none() {
                    self.selected_row = Some(q);
                }
            }
            "answer_progress" => {
                let event = data["event"].as_str().unwrap_or("");
                self.stage = "写入客户端".into();
                match event {
                    "at_first" => {
                        let ok = data["ok"].as_bool().unwrap_or(false);
                        self.push_log(if ok { LogLevel::Info } else { LogLevel::Error }, format!("作答落盘目录：{}；归位第 1 题：{}", data["paper_dir"].as_str().unwrap_or(""), if ok { "成功" } else { "失败" }));
                    }
                    "clicked" => {
                        let q = data["q"].as_i64().unwrap_or(0);
                        let handled = data["handled"].as_u64().unwrap_or(0) as f32;
                        let total = data["total"].as_u64().unwrap_or(1).max(1) as f32;
                        self.progress = 0.70 + (handled / total) * 0.25;
                        self.progress_text = format!("作答 {}/{} · 点击选项并追踪落盘文件", handled as u64, total as u64);
                        let no_write = data["no_write"].as_bool().unwrap_or(false);
                        let file = data["file"].as_str().unwrap_or("").to_string();
                        let letter = data["letter"].as_str().unwrap_or("").to_string();
                        let opt = data["option"].as_str().unwrap_or("").to_string();
                        if let Some(row) = self.rows.get_mut(&q) {
                            row.answer = letter.clone();
                            row.option = opt.clone();
                            row.file = file.clone();
                            row.no_write = no_write;
                            row.status = "已点击".into();
                        }
                        self.push_log(LogLevel::Info, format!("作答 {}：{} · {} · {}", handled as u64, letter, opt, if no_write { "无新写入（原本已选）".to_string() } else { format!("落盘 {}", file) }));
                    }
                    "option_not_found" => {
                        let q = data["q"].as_i64().unwrap_or(0);
                        if let Some(row) = self.rows.get_mut(&q) {
                            row.status = "选项未找到".into();
                            row.verify = "option_not_found".into();
                        }
                        self.push_log(LogLevel::Error, format!("第 {} 题：界面上没有找到期望选项「{}」", q, data["pick"].as_str().unwrap_or("")));
                    }
                    "unknown" => {
                        self.push_log(LogLevel::Warn, format!("界面出现未知题干，已跳过：{}", data["stem"].as_str().unwrap_or("")));
                    }
                    _ => {}
                }
            }
            "verify_result" => {
                if let Ok(vr) = serde_json::from_value::<VerifyResult>(data) {
                    self.apply_verify(&vr);
                }
            }
            "report_ready" => {
                if let Some(p) = data["path"].as_str() {
                    self.last_report = Some(p.to_string());
                    self.push_log(LogLevel::Success, format!("练习报告已生成：{}", p));
                }
            }
            "run_finished" => {
                self.running = false;
                let status = data["status"].as_str().unwrap_or("").to_string();
                let message = data["message"].as_str().unwrap_or("").to_string();
                self.last_message = message.clone();
                if let Some(path) = data["report_path"].as_str() {
                    self.last_report = Some(path.to_string());
                }
                self.progress_text = message.clone();
                match status.as_str() {
                    "verified" => {
                        self.stage = "全部完成 · 校验通过".into();
                        self.progress = 1.0;
                        self.toast(ToastKind::Success, format!("全部完成：{}", message));
                        self.push_log(LogLevel::Success, format!("运行结束：{}", message));
                    }
                    "solved" => {
                        self.stage = "解题完成".into();
                        self.progress = self.progress.max(0.70);
                        self.toast(ToastKind::Success, message.clone());
                        self.push_log(LogLevel::Success, message.clone());
                    }
                    "needs_attention" => {
                        self.stage = "需要处理".into();
                        self.toast(ToastKind::Warn, message.clone());
                        self.push_log(LogLevel::Warn, message.clone());
                    }
                    "verify_incomplete" => {
                        self.stage = "校验未完全通过".into();
                        self.progress = 1.0;
                        self.toast(ToastKind::Warn, message.clone());
                        self.push_log(LogLevel::Warn, message.clone());
                    }
                    "cancelled" => {
                        self.stage = "已取消".into();
                        self.toast(ToastKind::Info, message.clone());
                        self.push_log(LogLevel::Warn, message.clone());
                    }
                    _ => {
                        self.stage = "出错".into();
                        self.toast(ToastKind::Error, message.clone());
                        self.push_log(LogLevel::Error, message.clone());
                    }
                }
                self.refresh_status();
                self.refresh_runs();
            }
            "cancel_requested" => {
                self.push_log(LogLevel::Warn, "已发送取消请求，正在安全停止…");
            }
            "edge_guard" => {
                if let Ok(g) = serde_json::from_value::<EdgeGuardStatus>(data) {
                    let was_active = self.guard.active;
                    let now_active = g.active;
                    let last = g.last_message.clone();
                    self.guard = g.clone();
                    if let Some(st) = self.status.as_mut() {
                        st.edge_guard = g;
                    }
                    if was_active && !now_active {
                        self.push_log(LogLevel::Info, format!("Edge 练习保护结束：{}", last));
                    }
                }
            }
            "ai_call_start" => {
                self.ai_live = Some(AiLive {
                    call_id: data["call_id"].as_str().unwrap_or("").to_string(),
                    purpose: data["purpose"].as_str().unwrap_or("chat").to_string(),
                    site_name: data["site_name"].as_str().unwrap_or("").to_string(),
                    model: data["model"].as_str().unwrap_or("").to_string(),
                    started_at: data["started_at"].as_str().unwrap_or("").to_string(),
                    started: Some(Instant::now()),
                    preview: data["preview"].as_str().unwrap_or("").to_string(),
                    status: "streaming".into(),
                    ..Default::default()
                });
                self.ai_selected_call = None;
                self.ai_call_detail = None;
            }
            "ai_reasoning_delta" => {
                let cid = data["call_id"].as_str().unwrap_or("");
                if let Some(live) = self.ai_live.as_mut() {
                    if live.call_id == cid {
                        live.reasoning.push_str(data["text"].as_str().unwrap_or(""));
                    }
                }
            }
            "ai_content_delta" => {
                let cid = data["call_id"].as_str().unwrap_or("");
                if let Some(live) = self.ai_live.as_mut() {
                    if live.call_id == cid {
                        live.content.push_str(data["text"].as_str().unwrap_or(""));
                    }
                }
            }
            "ai_call_reset" => {
                let cid = data["call_id"].as_str().unwrap_or("");
                if let Some(live) = self.ai_live.as_mut() {
                    if live.call_id == cid {
                        live.reasoning.clear();
                        live.content.clear();
                        live.total_tokens = 0;
                        live.cost = 0.0;
                        live.status = "streaming".into();
                    }
                }
            }
            "ai_usage" => {
                let cid = data["call_id"].as_str().unwrap_or("");
                if let Some(live) = self.ai_live.as_mut() {
                    if live.call_id == cid {
                        live.prompt_tokens = data["prompt_tokens"].as_u64().unwrap_or(0);
                        live.completion_tokens = data["completion_tokens"].as_u64().unwrap_or(0);
                        live.reasoning_tokens = data["reasoning_tokens"].as_u64().unwrap_or(0);
                        live.total_tokens = data["total_tokens"].as_u64().unwrap_or(0);
                        live.cost = data["cost"].as_f64().unwrap_or(0.0);
                        live.usage_estimated = data["usage_estimated"].as_bool().unwrap_or(false);
                    }
                }
            }
            "ai_call_end" => {
                let cid = data["call_id"].as_str().unwrap_or("").to_string();
                let status = data["status"].as_str().unwrap_or("ok").to_string();
                let error = data["error"].as_str().unwrap_or("").to_string();
                let mut log_line = String::new();
                if let Some(live) = self.ai_live.as_mut() {
                    if live.call_id == cid {
                        live.status = status.clone();
                        live.error = error.clone();
                        live.latency_ms = data["latency_ms"].as_u64().unwrap_or(0);
                        live.first_token_ms = data["first_token_ms"].as_u64();
                        if data["total_tokens"].as_u64().is_some() {
                            live.prompt_tokens = data["prompt_tokens"].as_u64().unwrap_or(live.prompt_tokens);
                            live.completion_tokens = data["completion_tokens"].as_u64().unwrap_or(live.completion_tokens);
                            live.reasoning_tokens = data["reasoning_tokens"].as_u64().unwrap_or(live.reasoning_tokens);
                            live.total_tokens = data["total_tokens"].as_u64().unwrap_or(live.total_tokens);
                            live.cost = data["cost"].as_f64().unwrap_or(live.cost);
                            live.usage_estimated = data["usage_estimated"].as_bool().unwrap_or(live.usage_estimated);
                        }
                        live.finish_reason = data["finish_reason"].as_str().unwrap_or("").to_string();
                        if !data["model"].as_str().unwrap_or("").is_empty() {
                            live.model = data["model"].as_str().unwrap_or("").to_string();
                        }
                        log_line = format!(
                            "AI 调用{} · {} · {} · {} ms · {} tokens",
                            if status == "ok" { "完成" } else { "失败" },
                            ai_purpose_label(&live.purpose),
                            if live.model.is_empty() { "—" } else { &live.model },
                            live.latency_ms,
                            live.total_tokens
                        );
                    }
                }
                if !log_line.is_empty() {
                    if status == "ok" {
                        self.push_log(LogLevel::Info, log_line);
                    } else {
                        self.push_log(LogLevel::Error, format!("{}：{}", log_line, error));
                    }
                }
                self.refresh_ai_calls();
            }
            "config_updated" => {
                if let Ok(parsed) = serde_json::from_value::<AiConfig>(data["ai"].clone()) {
                    self.apply_ai_config(parsed);
                }
            }
            "bank_updated" => {}
            _ => {}
        }
    }

    // ------------------------------------------------------------------ actions
    fn start_run(&mut self) {
        if self.running {
            return;
        }
        if self.guard.active {
            self.toast(ToastKind::Warn, "Edge 练习保护运行中，请先结束保护并恢复练习客户端");
            self.tab = Tab::Tools;
            self.tool = ToolKind::Edge;
            return;
        }
        if !self.connected {
            self.toast(ToastKind::Error, "Python Agent 尚未连接");
            return;
        }
        self.running = true;
        self.stage = "启动中".into();
        self.progress = 0.0;
        self.progress_text = "正在启动智能答题流程…".into();
        self.tab = Tab::Smart;
        self.send("run", json!({"total": self.total, "mode": self.mode, "auto_answer": self.auto_answer}), Pending::Command("run"));
    }

    fn start_command(&mut self, name: &'static str) {
        if self.running || !self.connected {
            if !self.connected {
                self.toast(ToastKind::Error, "Python Agent 尚未连接");
            }
            return;
        }
        if self.guard.active {
            self.toast(ToastKind::Warn, "Edge 练习保护运行中，请先结束保护并恢复练习客户端");
            self.tab = Tab::Tools;
            self.tool = ToolKind::Edge;
            return;
        }
        match name {
            "scan" => {
                self.running = true;
                self.rows.clear();
                self.selected_row = None;
                self.verify_result = None;
                self.last_report = None;
                self.stage = "扫描题目".into();
                self.progress = 0.0;
                self.progress_text = "准备扫描…".into();
                self.push_log(LogLevel::Info, format!("开始扫描（题量上限 {}）", self.total));
                self.send("scan", json!({"total": self.total}), Pending::Command("scan"));
            }
            "solve" => {
                let Some(run_id) = self.run_id.clone() else {
                    self.toast(ToastKind::Warn, "请先扫描题目");
                    return;
                };
                self.running = true;
                self.stage = "AI 解题".into();
                self.progress = 0.30;
                self.progress_text = "正在解题…".into();
                self.push_log(LogLevel::Info, format!("开始解题 · 模式 {}", self.mode));
                self.send("solve", json!({"run_id": run_id, "mode": self.mode}), Pending::Command("solve"));
            }
            "answer" => {
                let Some(run_id) = self.run_id.clone() else {
                    self.toast(ToastKind::Warn, "请先完成扫描与解题");
                    return;
                };
                self.running = true;
                self.stage = "写入客户端".into();
                self.progress = 0.70;
                self.progress_text = "正在写入答案…".into();
                self.send("answer", json!({"run_id": run_id}), Pending::Command("answer"));
            }
            "verify" => {
                let Some(run_id) = self.run_id.clone() else {
                    self.toast(ToastKind::Warn, "还没有可校验的运行记录");
                    return;
                };
                self.running = true;
                self.stage = "回读校验".into();
                self.send("verify", json!({"run_id": run_id}), Pending::Command("verify"));
            }
            "report" => {
                let Some(run_id) = self.run_id.clone() else {
                    self.toast(ToastKind::Warn, "还没有可生成报告的运行记录");
                    return;
                };
                self.running = true;
                self.send("report", json!({"run_id": run_id}), Pending::Command("report"));
            }
            _ => {}
        }
    }

    fn cancel_run(&mut self) {
        self.send("cancel", json!({}), Pending::Status);
    }

    fn save_settings(&mut self) {
        // AI sites/keys/models are managed through the dedicated AI commands
        // (AI 监控 page); settings only persists client/agent defaults.
        let patch = json!({
            "client": {"default_total": self.cfg_total},
            "agent": {"mode": self.cfg_mode, "auto_answer": self.cfg_auto},
        });
        self.send("save_config", json!({"patch": patch}), Pending::SaveConfig);
    }

    fn test_ai(&mut self) {
        if self.testing_ai {
            return;
        }
        self.testing_ai = true;
        self.ai_test = None;
        let site_id = if self.ai_test_site_id.is_empty() { self.ai_config.active_site.clone() } else { self.ai_test_site_id.clone() };
        let mut settings = json!({
            "provider": self.cfg_provider,
            "base_url": self.cfg_base_url.trim(),
            "model": self.cfg_model.trim(),
            "timeout": self.cfg_timeout,
            "max_retries": 0,
        });
        if !site_id.is_empty() {
            settings["site_id"] = json!(site_id);
        }
        if !self.cfg_api_key.trim().is_empty() {
            settings["api_key"] = json!(self.cfg_api_key.trim());
        }
        self.push_log(LogLevel::Info, format!("正在测试 AI 接口 {} …", self.cfg_base_url.trim()));
        self.send("test_ai", json!({"settings": settings}), Pending::TestAi);
    }

    fn rebuild_bank(&mut self) {
        if self.running {
            return;
        }
        self.send("rebuild_bank", json!({}), Pending::Rebuild);
        self.push_log(LogLevel::Info, "正在从历史练习记录重建题库…");
    }

    // ------------------------------------------------------------------ toolbox actions
    fn refresh_wlks(&mut self) {
        if !self.connected {
            return;
        }
        self.send("wlks_status", json!({}), Pending::WlksStatus);
    }

    fn wlks_read(&mut self) {
        if !self.connected || self.wlks_loading {
            return;
        }
        self.wlks_loading = true;
        self.wlks_error.clear();
        self.wlks_apply_result = None;
        self.wlks_apply_confirm = false;
        self.wlks_ai_markdown.clear();
        self.wlks_ai_model.clear();
        self.wlks_ai_latency_ms = None;
        self.wlks_ai_from_bank = false;
        self.wlks_ai_apply_ready = false;
        self.wlks_ai_apply_confirm = false;
        self.wlks_ai_apply_result = None;
        self.wlks_ai_plan_steps = 0;
        self.wlks_ai_steps.clear();
        self.wlks_verify_result = None;
        self.wlks_report_path = None;
        self.wlks_report_markdown.clear();
        self.send("wlks_read_question", json!({}), Pending::WlksRead);
    }

    /// Request one page of the question bank from the SQLite backend.
    fn bank_request(&mut self) {
        let page = self.bank_page.max(1);
        let query = self.bank_search.trim().to_string();
        let kind = if self.bank_filter == "all" { "all".to_string() } else { self.bank_filter.clone() };
        self.bank_last_query = query.clone();
        self.bank_last_kind = kind.clone();
        self.send(
            "get_questions",
            json!({"query": query, "kind": kind, "page": page, "page_size": 100}),
            Pending::Questions,
        );
    }

    /// Reload the bank keeping the current filter/page.
    fn bank_reload(&mut self) {
        self.bank_request();
    }

    fn bank_begin_edit(&mut self, q: &FlatQuestion) {
        self.bank_editing = true;
        self.bank_edit_error.clear();
        self.bank_edit_answer = q.answer.clone();
        self.bank_edit_stem = if q.kind == "mysql_practical" { q.title.clone() } else { q.stem.clone() };
        self.bank_edit_options = q.options.join("\n");
        self.bank_edit_explanation = q.explanation.clone();
        self.bank_edit_mnemonic = q.mnemonic.clone();
    }

    fn bank_save_edit(&mut self, q: &FlatQuestion) {
        if self.bank_saving {
            return;
        }
        self.bank_edit_error.clear();
        let mut patch = json!({
            "stem": self.bank_edit_stem.trim(),
            "title": self.bank_edit_stem.trim(),
            "explanation": self.bank_edit_explanation.trim(),
            "mnemonic": self.bank_edit_mnemonic.trim(),
        });
        if q.kind == "choice" {
            let options: Vec<String> = self.bank_edit_options.lines().map(|s| s.trim().to_string()).filter(|s| !s.is_empty()).collect();
            if options.len() < 2 {
                self.bank_edit_error = "选项至少需要 2 项（每行一个选项）".into();
                return;
            }
            patch["options"] = json!(options);
            patch["answer"] = json!(self.bank_edit_answer.trim().to_uppercase());
        }
        self.bank_saving = true;
        self.send("update_question", json!({"id": q.id, "patch": patch}), Pending::QuestionUpdate);
    }

    fn bank_delete_one(&mut self, qid: &str) {
        if self.bank_saving {
            return;
        }
        self.bank_saving = true;
        self.send("delete_questions", json!({"ids": [qid]}), Pending::QuestionsDelete);
    }

    fn bank_delete_checked(&mut self) {
        if self.bank_saving || self.bank_checked.is_empty() {
            return;
        }
        self.bank_saving = true;
        let ids: Vec<String> = self.bank_checked.iter().cloned().collect();
        self.send("delete_questions", json!({"ids": ids}), Pending::QuestionsDelete);
    }

    /// Show a question collected earlier in this session's bank (review / offline study).
    fn wlks_load_collected(&mut self, qid: &str) {
        let Some(q) = self.questions.iter().find(|q| q.id == qid).cloned() else {
            return;
        };
        self.wlks_guide = None;
        self.wlks_apply_result = None;
        self.wlks_apply_confirm = false;
        self.wlks_ai_markdown.clear();
        self.wlks_ai_model.clear();
        self.wlks_ai_latency_ms = None;
        self.wlks_ai_apply_ready = false;
        self.wlks_ai_apply_confirm = false;
        self.wlks_ai_apply_result = None;
        self.wlks_ai_plan_steps = 0;
        self.wlks_ai_from_bank = false;
        self.wlks_ai_steps.clear();
        self.wlks_verify_result = None;
        self.wlks_report_path = None;
        self.wlks_report_markdown.clear();
        let cached = self.load_saved_mysql_answer(&q);
        self.wlks_question = Some(q);
        if cached {
            self.push_log(LogLevel::Success, format!("已载入题库保存的 MySQL 解答（{} 步），可离线直接套用", self.wlks_ai_plan_steps));
        }
        self.wlks_error.clear();
        self.wlks_history = true;
        self.mysql_scroll_reset = 16;
        self.send("wlks_guide", json!({"question_id": qid}), Pending::WlksGuide);
    }

    fn wlks_begin_apply(&mut self) {
        if self.wlks_question.is_none() || self.wlks_applying || self.wlks_guide.as_ref().map(|g| !g.available).unwrap_or(true) {
            return;
        }
        self.wlks_error.clear();
        self.wlks_apply_result = None;
        self.wlks_apply_confirm = true;
    }

    fn wlks_do_apply(&mut self) {
        if self.wlks_applying {
            return;
        }
        self.wlks_applying = true;
        self.wlks_apply_confirm = false;
        self.wlks_error.clear();
        let qid = self.wlks_question.as_ref().map(|q| q.id.clone());
        self.send("wlks_apply_all", json!({"question_id": qid, "confirm": true}), Pending::WlksApply);
    }

    fn wlks_ai_begin_apply(&mut self) {
        if self.wlks_question.is_none() || self.wlks_ai_applying || !self.wlks_ai_apply_ready {
            return;
        }
        self.wlks_error.clear();
        self.wlks_ai_apply_result = None;
        self.wlks_ai_apply_confirm = true;
    }

    fn wlks_ai_do_apply(&mut self) {
        if self.wlks_ai_applying || !self.wlks_ai_apply_ready || !self.wlks_ai_apply_confirm {
            return;
        }
        self.wlks_ai_applying = true;
        self.wlks_ai_apply_confirm = false;
        self.wlks_error.clear();
        let qid = self.wlks_question.as_ref().map(|q| q.id.clone());
        self.send("wlks_ai_apply", json!({"question_id": qid, "confirm": true}), Pending::WlksAiApply);
    }

    fn wlks_run_sql(&mut self) {
        if self.wlks_sql_running {
            return;
        }
        let sql = self.wlks_sql.trim().to_string();
        if sql.is_empty() {
            self.toast(ToastKind::Warn, "请先输入要执行的 SQL");
            return;
        }
        self.wlks_sql_running = true;
        self.wlks_sql_output = None;
        let qid = self.wlks_question.as_ref().map(|q| q.id.clone());
        self.send("wlks_run_sql", json!({"sql": sql, "question_id": qid}), Pending::WlksSql);
    }

    fn wlks_ai_analyze(&mut self) {
        if self.wlks_ai_running || self.wlks_question.is_none() {
            return;
        }
        self.wlks_ai_running = true;
        self.wlks_ai_started = Some(Instant::now());
        self.wlks_ai_latency_ms = None;
        self.wlks_ai_from_bank = false;
        self.wlks_error.clear();
        self.wlks_ai_apply_ready = false;
        self.wlks_ai_apply_confirm = false;
        self.wlks_ai_apply_result = None;
        self.wlks_ai_plan_steps = 0;
        self.wlks_ai_markdown.clear();
        self.wlks_ai_model.clear();
        self.wlks_ai_steps.clear();
        self.wlks_verify_result = None;
        self.wlks_report_path = None;
        self.wlks_report_markdown.clear();
        let qid = self.wlks_question.as_ref().map(|q| q.id.clone());
        self.send("wlks_ai_analyze", json!({"question_id": qid}), Pending::WlksAi);
    }

    fn wlks_solve_begin(&mut self) {
        if self.wlks_ai_running || self.wlks_question.is_none() {
            self.wlks_one_click = false;
            return;
        }
        self.wlks_ai_running = true;
        self.wlks_ai_started = Some(Instant::now());
        self.wlks_ai_latency_ms = None;
        self.wlks_ai_from_bank = false;
        self.wlks_error.clear();
        self.wlks_ai_apply_ready = false;
        self.wlks_ai_apply_confirm = false;
        self.wlks_ai_apply_result = None;
        self.wlks_ai_plan_steps = 0;
        self.wlks_ai_markdown.clear();
        self.wlks_ai_model.clear();
        self.wlks_ai_steps.clear();
        self.wlks_verify_result = None;
        self.wlks_report_path = None;
        self.wlks_report_markdown.clear();
        let qid = self.wlks_question.as_ref().map(|q| q.id.clone());
        self.push_log(LogLevel::Info, format!("开始 MySQL 解题 · 模式 {}", mode_label(&self.mode)));
        self.send("wlks_solve", json!({"question_id": qid, "mode": self.mode}), Pending::WlksSolve);
    }

    fn wlks_one_click(&mut self) {
        if self.wlks_loading || self.wlks_ai_running || self.wlks_ai_applying {
            return;
        }
        if !self.connected {
            self.toast(ToastKind::Error, "Python Agent 尚未连接");
            return;
        }
        if self.guard.active {
            self.toast(ToastKind::Warn, "Edge 练习保护运行中，请先结束保护并恢复练习客户端");
            return;
        }
        self.wlks_one_click = true;
        self.push_log(LogLevel::Info, "一键智能答题：读取当前 MySQL 题目…");
        self.wlks_read();
    }

    fn wlks_verify(&mut self) {
        if self.wlks_verifying || self.wlks_question.is_none() {
            return;
        }
        if self.wlks_ai_steps.is_empty() && !self.wlks_ai_apply_ready {
            self.toast(ToastKind::Warn, "还没有可校验的解答，请先点击「仅解题」生成");
            return;
        }
        self.wlks_verifying = true;
        self.wlks_error.clear();
        self.wlks_verify_result = None;
        let qid = self.wlks_question.as_ref().map(|q| q.id.clone());
        let apply_result = self.wlks_ai_apply_result.as_ref().and_then(|r| serde_json::to_value(r).ok());
        self.send("wlks_verify", json!({"question_id": qid, "apply_result": apply_result}), Pending::WlksVerify);
    }

    fn wlks_report(&mut self) {
        if self.wlks_report_running || self.wlks_question.is_none() {
            return;
        }
        if self.wlks_ai_steps.is_empty() && self.wlks_ai_markdown.is_empty() {
            self.toast(ToastKind::Warn, "还没有可生成报告的解答，请先点击「仅解题」生成");
            return;
        }
        self.wlks_report_running = true;
        self.wlks_error.clear();
        let qid = self.wlks_question.as_ref().map(|q| q.id.clone());
        let apply_result = self.wlks_ai_apply_result.as_ref().and_then(|r| serde_json::to_value(r).ok());
        let verification = self.wlks_verify_result.as_ref().and_then(|v| serde_json::to_value(v).ok());
        self.send("wlks_report", json!({"question_id": qid, "apply_result": apply_result, "verification": verification}), Pending::WlksReport);
    }

    fn start_edge_guard(&mut self) {
        if self.guard.active || self.guard_starting {
            return;
        }
        if !self.connected {
            self.toast(ToastKind::Error, "Python Agent 尚未连接");
            return;
        }
        self.guard_starting = true;
        self.send("edge_guard_start", json!({}), Pending::GuardStart);
    }

    fn stop_edge_guard(&mut self) {
        if !self.connected {
            self.toast(ToastKind::Error, "Python Agent 尚未连接");
            return;
        }
        self.guard_starting = true;
        self.send("edge_guard_stop", json!({}), Pending::GuardStop);
    }

    fn codec_open_path(&mut self) {
        if self.codec_busy {
            return;
        }
        let path = self.codec_path.trim().trim_matches('"').trim().to_string();
        if path.is_empty() {
            self.toast(ToastKind::Warn, "请先选择或拖入 TTLX 配置文件 / .edit.txt");
            return;
        }
        if !self.connected {
            self.toast(ToastKind::Error, "Python Agent 尚未连接");
            return;
        }
        self.codec_busy = true;
        self.codec_error.clear();
        self.codec_confirm = false;
        self.codec_result = None;
        self.codec_loaded = false;
        self.codec_text.clear();
        self.codec_source.clear();
        self.codec_target.clear();
        self.codec_edit_path.clear();
        self.codec_count = 0;
        self.codec_capacity = None;
        self.codec_version = None;
        self.codec_type_name.clear();
        self.codec_backup_edit = None;
        self.send("codec_open", json!({"path": path}), Pending::CodecOpen);
    }

    fn codec_browse(&mut self) {
        if self.codec_busy {
            return;
        }
        if let Some(path) = rfd::FileDialog::new()
            .set_title("选择 TTLX 配置文件（如 Edge）或 .edit.txt 编辑文本")
            .pick_file()
        {
            self.codec_path = path.to_string_lossy().to_string();
            self.codec_open_path();
        }
    }

    fn codec_begin_restore(&mut self) {
        if !self.codec_loaded || self.codec_busy {
            return;
        }
        self.codec_error.clear();
        self.codec_result = None;
        self.codec_confirm = true;
    }

    fn codec_do_restore(&mut self) {
        if !self.codec_loaded || self.codec_busy {
            return;
        }
        self.codec_busy = true;
        self.codec_confirm = false;
        self.codec_error.clear();
        self.codec_result = None;
        let target = self.codec_target.clone();
        let text = self.codec_text.clone();
        let edit_path = if self.codec_edit_path.is_empty() { Value::Null } else { json!(self.codec_edit_path) };
        self.send("codec_encode", json!({"target": target, "text": text, "edit_path": edit_path}), Pending::CodecEncode);
    }

    fn handle_dropped_file(&mut self, path: std::path::PathBuf) {
        if self.running || self.codec_busy {
            return;
        }
        self.tab = Tab::Tools;
        self.tool = ToolKind::Codec;
        self.codec_path = path.to_string_lossy().to_string();
        self.codec_open_path();
    }

    fn open_path(&mut self, path: &str) {
        if path.is_empty() {
            return;
        }
        #[cfg(windows)]
        {
            let _ = std::process::Command::new("explorer").arg(path).spawn();
        }
        #[cfg(not(windows))]
        {
            let _ = std::process::Command::new("xdg-open").arg(path).spawn();
        }
    }

    // ------------------------------------------------------------------ sidebar
    fn render_sidebar(&mut self, ctx: &egui::Context) {
        egui::SidePanel::left("ttlx_sidebar")
            .exact_width(236.0)
            .resizable(false)
            .frame(egui::Frame::none().fill(SIDEBAR).inner_margin(egui::Margin { left: 18.0, right: 18.0, top: 22.0, bottom: 16.0 }))
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    let (rect, _) = ui.allocate_exact_size(egui::vec2(44.0, 44.0), Sense::hover());
                    ui.painter().rect_filled(rect, egui::Rounding::same(13.0), ACCENT);
                    ui.painter().rect_filled(egui::Rect::from_min_size(rect.min + egui::vec2(29.0, 7.0), egui::vec2(8.0, 8.0)), egui::Rounding::same(4.0), CYAN);
                    ui.painter().text(rect.center(), Align2::CENTER_CENTER, "T", FontId::new(26.0, FontFamily::Proportional), Color32::WHITE);
                    ui.add_space(4.0);
                    ui.vertical(|ui| {
                        ui.label(RichText::new("TTLX Studio").size(21.0).strong().color(TEXT));
                        ui.label(RichText::new("智能练习助手").size(12.0).color(MUTED));
                    });
                });
                ui.add_space(26.0);
                ui.label(RichText::new("工 作 台").size(11.0).color(FAINT));
                ui.add_space(6.0);
                let items = [
                    (Tab::Overview, "总览", "Overview", ACCENT_LIGHT),
                    (Tab::Smart, "智能答题", "Agent", GREEN),
                    (Tab::Bank, "题库", "Bank", VIOLET),
                    (Tab::Tools, "工具箱", "Tools", PINK),
                    (Tab::Ai, "AI 调用", "Calls", CYAN),
                    (Tab::Settings, "设置", "Settings", AMBER),
                ];
                for (tab, title, sub, color) in items {
                    let selected = self.tab == tab;
                    let (rect, resp) = ui.allocate_exact_size(egui::vec2(ui.available_width(), 46.0), Sense::click());
                    let resp = resp.on_hover_cursor(egui::CursorIcon::PointingHand);
                    if selected {
                        ui.painter().rect_filled(rect, egui::Rounding::same(11.0), CARD_ALT);
                        let bar = egui::Rect::from_min_size(rect.min + egui::vec2(0.0, 10.0), egui::vec2(3.0, 26.0));
                        ui.painter().rect_filled(bar, egui::Rounding::same(2.0), color);
                    } else if resp.hovered() {
                        ui.painter().rect_filled(rect, egui::Rounding::same(11.0), Color32::from_rgb(17, 25, 42));
                    }
                    ui.painter().text(rect.min + egui::vec2(18.0, 23.0), Align2::LEFT_CENTER, title, FontId::new(15.5, FontFamily::Proportional), if selected { TEXT } else { MUTED });
                    ui.painter().text(rect.max - egui::vec2(14.0, 23.0), Align2::RIGHT_CENTER, sub, FontId::new(11.0, FontFamily::Proportional), if selected { color } else { FAINT });
                    if resp.clicked() {
                        self.tab = tab;
                    }
                }
                ui.add_space(22.0);
                ui.label(RichText::new("运 行 状 态").size(11.0).color(FAINT));
                ui.add_space(6.0);
                soft_frame().show(ui, |ui| {
                    ui.set_min_width(ui.available_width());
                    ui.horizontal(|ui| {
                        let (dot, _) = ui.allocate_exact_size(egui::vec2(9.0, 9.0), Sense::hover());
                        ui.painter().circle_filled(dot.center(), 4.0, if self.connected { GREEN } else { RED });
                        ui.label(RichText::new(if self.connected { "Python Agent 在线" } else { "Agent 未连接" }).size(12.5).color(if self.connected { TEXT } else { RED }));
                    });
                    ui.add_space(2.0);
                    ui.label(RichText::new(format!("Rust UI · v{}", APP_VERSION)).size(11.5).color(FAINT));
                });

                let avail = ui.available_height();
                if avail > 126.0 {
                    ui.add_space(avail - 126.0);
                }
                soft_frame().show(ui, |ui| {
                    ui.set_min_width(ui.available_width());
                    ui.label(RichText::new("练习 / 模拟模式").size(12.0).strong().color(AMBER));
                    ui.add_space(2.0);
                    ui.label(RichText::new("本工具用于自主练习与错题复盘，请勿在真实考试中使用。").size(11.0).color(MUTED));
                });
                ui.add_space(8.0);
                ui.label(RichText::new("Rust egui · Python Agent").size(11.0).color(FAINT));
            });
    }

    // ------------------------------------------------------------------ header
    fn render_header(&mut self, ui: &mut egui::Ui) {
        let (title, subtitle) = match self.tab {
            Tab::Overview => ("工作台总览", "客户端、题库与 AI 引擎的运行概况"),
            Tab::Smart => ("智能答题", "扫描题目 → 题库 / AI 解题 → 写入客户端 → 落盘校验"),
            Tab::Ai => ("AI 调用", "思考日志 · 耗时与 token · 调用历史 · 站点 / Key / 模型管理"),
            Tab::Mysql => ("MySQL 实操", "读取 WLKS / TTLX 练习题目 · 分步参考解答 · 本地 MySQL 练习台"),
            Tab::Bank => ("练习题库", "来自历史练习记录的题干、答案与解析"),
            Tab::Tools => ("工具箱", "Edge 练习兼容 · TTLX 配置解码 / 还原"),
            Tab::Settings => ("设置", "AI 模型、客户端参数与默认解题策略"),
            Tab::About => ("关于", "版本信息、运行环境与更新记录"),
        };
        ui.horizontal(|ui| {
            ui.vertical(|ui| {
                ui.label(RichText::new(title).size(26.0).strong().color(TEXT));
                ui.add_space(2.0);
                ui.label(RichText::new(subtitle).size(13.0).color(MUTED));
            });
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                let connected = self.connected;
                let ai_ready = self.status.as_ref().map(|s| s.ai.ready).unwrap_or(false);
                let client_running = self.status.as_ref().map(|s| s.client.running).unwrap_or(false);
                chip(ui, if connected { "● Agent 在线" } else { "● Agent 离线" }, if connected { GREEN } else { RED });
                chip(ui, if ai_ready { "● AI 已配置" } else { "● AI 未配置" }, if ai_ready { CYAN } else { AMBER });
                chip(ui, if client_running { "● 客户端运行中" } else { "● 客户端未运行" }, if client_running { GREEN } else { FAINT });
                if self.guard.active {
                    chip(ui, "● Edge 保护中", AMBER);
                }
            });
        });
    }

    // ------------------------------------------------------------------ overview
    fn render_overview(&mut self, ui: &mut egui::Ui) {
        let bank_stats = self.bank.as_ref().map(|b| b.stats.clone()).unwrap_or_default();
        let status = self.status.clone();
        let runs_snapshot = self.runs.clone();

        // Hero banner
        egui::Frame::none()
            .fill(Color32::from_rgb(22, 33, 61))
            .rounding(egui::Rounding::same(16.0))
            .inner_margin(egui::Margin::same(24.0))
            .stroke(Stroke::new(1.0, Color32::from_rgb(48, 72, 125)))
            .show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                ui.horizontal(|ui| {
                    ui.vertical(|ui| {
                        chip(ui, "AI × 题库 × 自动化", ACCENT_LIGHT);
                        ui.add_space(8.0);
                        ui.label(RichText::new("把重复留给 Agent，把时间留给理解。").size(25.0).strong().color(Color32::WHITE));
                        ui.add_space(6.0);
                        ui.label(RichText::new("本地题库优先命中，未收录题目交给大模型推理；作答后逐题回读客户端落盘文件，确认真实保存结果。").size(13.5).color(Color32::from_rgb(184, 201, 232)));
                        ui.add_space(14.0);
                        ui.horizontal(|ui| {
                            if primary_button(ui, "开始智能答题  →", ACCENT, 170.0).clicked() {
                                self.tab = Tab::Smart;
                            }
                            if ghost_button(ui, "浏览题库", 110.0).clicked() {
                                self.tab = Tab::Bank;
                            }
                            if ghost_button(ui, "AI 设置", 100.0).clicked() {
                                self.tab = Tab::Settings;
                            }
                            if ghost_button(ui, "工具箱", 92.0).clicked() {
                                self.tab = Tab::Tools;
                            }
                        });
                    });
                    ui.with_layout(Layout::right_to_left(Align::TOP), |ui| {
                        let (rect, _) = ui.allocate_exact_size(egui::vec2(128.0, 128.0), Sense::hover());
                        let c = rect.center();
                        ui.painter().circle_filled(c, 58.0, Color32::from_rgba_unmultiplied(79, 140, 255, 28));
                        ui.painter().circle_stroke(c, 58.0, Stroke::new(1.5, Color32::from_rgba_unmultiplied(125, 211, 252, 110)));
                        ui.painter().circle_filled(c, 40.0, Color32::from_rgba_unmultiplied(34, 211, 238, 34));
                        ui.painter().text(c, Align2::CENTER_CENTER, "AI", FontId::new(38.0, FontFamily::Proportional), Color32::WHITE);
                        ui.painter().circle_filled(c + egui::vec2(46.0, -40.0), 7.0, GREEN);
                        ui.painter().circle_filled(c + egui::vec2(-52.0, 26.0), 5.0, VIOLET);
                        ui.painter().circle_filled(c + egui::vec2(34.0, 52.0), 4.0, CYAN);
                    });
                });
            });
        ui.add_space(16.0);

        // Stat cards
        ui.columns(4, |cols| {
            stat_card(&mut cols[0], "题库题目", &bank_stats.questions.to_string(), &format!("{} 道去重题干", bank_stats.unique_stems), ACCENT_LIGHT);
            stat_card(&mut cols[1], "可检索试卷", &bank_stats.question_papers.to_string(), &format!("另有 {} 份答案存档", bank_stats.papers.saturating_sub(bank_stats.question_papers)), VIOLET);
            stat_card(&mut cols[2], "含解析题目", &bank_stats.explained.to_string(), "解析 + 速记口诀", GREEN);
            stat_card(&mut cols[3], "历史运行", &self.runs.len().to_string(), "本地保存的报告与日志", AMBER);
        });
        ui.add_space(16.0);

        ui.columns(2, |cols| {
            // Client status card
            card_frame().show(&mut cols[0], |ui| {
                ui.set_min_width(ui.available_width());
                ui.horizontal(|ui| {
                    ui.label(RichText::new("客户端状态").size(17.0).strong().color(TEXT));
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if ghost_button(ui, "刷新", 68.0).clicked() {
                            self.refresh_status();
                        }
                    });
                });
                ui.add_space(6.0);
                match &status {
                    Some(st) => {
                        let c = &st.client;
                        info_row(ui, "进程", if c.running { "运行中" } else { "未运行" }, if c.running { GREEN } else { MUTED });
                        info_row(ui, "主窗口", if c.title.is_empty() { "—" } else { &c.title }, if c.hwnd > 0 { GREEN } else { FAINT });
                        info_row(ui, "安装目录", if c.installed { "已找到 TTLX 客户端" } else { "未找到" }, if c.installed { GREEN } else { AMBER });
                        info_row(ui, "落盘目录", if c.answer_root_exists { "已生成" } else { "尚未生成（进入练习后创建）" }, if c.answer_root_exists { GREEN } else { MUTED });
                        match &c.latest_paper {
                            Some(p) => info_row(ui, "最近练习卷", &format!("{} · {} 个文件", p.name, p.files), CYAN),
                            None => info_row(ui, "最近练习卷", "暂无", FAINT),
                        }
                        ui.add_space(4.0);
                        ui.label(RichText::new(format!("安装路径：{}", c.install_dir)).size(11.5).color(FAINT));
                    }
                    None => {
                        ui.label(RichText::new("正在读取状态…").color(MUTED));
                    }
                }
            });
            // AI status card
            card_frame().show(&mut cols[1], |ui| {
                ui.set_min_width(ui.available_width());
                ui.horizontal(|ui| {
                    ui.label(RichText::new("AI 引擎").size(17.0).strong().color(TEXT));
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if ghost_button(ui, "配置", 68.0).clicked() {
                            self.tab = Tab::Settings;
                        }
                    });
                });
                ui.add_space(6.0);
                match &status {
                    Some(st) => {
                        let ai = &st.ai;
                        info_row(ui, "状态", if ai.ready { "已配置，可自动解题" } else { "未配置（仅使用本地题库）" }, if ai.ready { GREEN } else { AMBER });
                        info_row(ui, "服务商", if ai.provider.is_empty() { "—" } else { &ai.provider }, TEXT);
                        info_row(ui, "模型", if ai.model.is_empty() { "—" } else { &ai.model }, CYAN);
                        info_row(ui, "接口地址", if ai.base_url.is_empty() { "—" } else { &ai.base_url }, MUTED);
                        info_row(ui, "API Key", if ai.api_key_set { "已保存在本机" } else { "未设置" }, if ai.api_key_set { GREEN } else { MUTED });
                        info_row(ui, "落盘回读", if st.saved_reader.available { "32 位解码器可用" } else { "不可用" }, if st.saved_reader.available { GREEN } else { AMBER });
                    }
                    None => {
                        ui.label(RichText::new("正在读取状态…").color(MUTED));
                    }
                }
            });
        });
        ui.add_space(16.0);

        // Recent runs
        card_frame().show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.label(RichText::new("最近运行").size(17.0).strong().color(TEXT));
                ui.label(RichText::new("每一次扫描、解题、作答与校验都会留下可追溯记录").size(12.0).color(FAINT));
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if ghost_button(ui, "刷新记录", 92.0).clicked() {
                        self.refresh_runs();
                    }
                });
            });
            ui.add_space(4.0);
            if self.runs.is_empty() {
                ui.label(RichText::new("还没有运行记录。到「智能答题」页开始第一次练习吧。").size(13.0).color(MUTED));
            } else {
                for run in runs_snapshot.iter().take(6) {
                    ui.horizontal(|ui| {
                        let color = run_status_color(&run.status);
                        ui.label(RichText::new("●").size(12.0).color(color));
                        ui.label(RichText::new(&run.run_id).size(13.0).strong().color(TEXT));
                        chip(ui, run_status_text(&run.status), color);
                        ui.label(RichText::new(if run.message.is_empty() { run.created_at.clone() } else { run.message.clone() }).size(12.0).color(MUTED));
                        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                            if run.has_report && ghost_button(ui, "打开报告", 82.0).clicked() {
                                let path = self.root.join("runs").join(&run.run_id).join("report.md");
                                self.open_path(&path.to_string_lossy());
                            }
                        });
                    });
                }
            }
        });
    }

    // ------------------------------------------------------------------ smart answer
    fn render_smart(&mut self, ui: &mut egui::Ui) {
        let guard_active = self.guard.active;
        // Controls
        card_frame().show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal_wrapped(|ui| {
                ui.label(RichText::new("解题模式").size(12.5).color(MUTED));
                egui::ComboBox::from_id_source("smart_mode")
                    .selected_text(RichText::new(mode_label(&self.mode)).color(TEXT))
                    .width(132.0)
                    .show_ui(ui, |ui| {
                        ui.selectable_value(&mut self.mode, "bank_first".to_string(), "题库优先 + AI 补漏");
                        ui.selectable_value(&mut self.mode, "bank_only".to_string(), "仅本地题库");
                        ui.selectable_value(&mut self.mode, "ai_only".to_string(), "仅 AI 解题");
                    });
                ui.add_space(8.0);
                ui.label(RichText::new("扫描上限").size(12.5).color(MUTED));
                ui.add(egui::DragValue::new(&mut self.total).range(1..=200).speed(1));
                ui.add_space(8.0);
                ui.checkbox(&mut self.auto_answer, RichText::new("解完自动写入客户端").size(13.0).color(TEXT));
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if self.running {
                        if danger_button(ui, "■  取消任务", 128.0).clicked() {
                            self.cancel_run();
                        }
                    } else {
                        ui.add_enabled_ui(!guard_active, |ui| {
                            if primary_button(ui, "▶  一键智能答题", ACCENT, 190.0).clicked() {
                                self.start_run();
                            }
                        });
                    }
                });
            });
            ui.add_space(6.0);
            ui.horizontal_wrapped(|ui| {
                let enabled = !self.running && self.connected && !guard_active;
                if small_action(ui, "仅扫描", enabled).clicked() {
                    self.start_command("scan");
                }
                if small_action(ui, "仅解题", enabled && self.run_id.is_some()).clicked() {
                    self.start_command("solve");
                }
                if small_action(ui, "写入答案", enabled && self.run_id.is_some()).clicked() {
                    self.start_command("answer");
                }
                if small_action(ui, "回读校验", enabled && self.run_id.is_some()).clicked() {
                    self.start_command("verify");
                }
                if small_action(ui, "生成报告", enabled && self.run_id.is_some()).clicked() {
                    self.start_command("report");
                }
                ui.add_space(6.0);
                if let Some(rid) = &self.run_id {
                    ui.label(RichText::new(format!("当前运行：{}", rid)).size(12.0).color(FAINT));
                }
            });
            if guard_active {
                ui.add_space(4.0);
                ui.label(RichText::new("Edge 练习保护运行中：练习客户端已暂停，答题功能已锁定。请到「工具箱」结束保护并恢复客户端后再操作。").size(12.5).color(AMBER));
            }
        });
        ui.add_space(12.0);

        // Progress
        card_frame().show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.label(RichText::new("运行进度").size(14.0).strong().color(TEXT));
                chip(ui, &self.stage, if self.running { ACCENT_LIGHT } else if self.verify_result.as_ref().map(|v| v.ok).unwrap_or(false) { GREEN } else { MUTED });
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    ui.label(RichText::new(&self.progress_text).size(12.5).color(MUTED));
                });
            });
            ui.add_space(4.0);
            ui.add(
                egui::ProgressBar::new(self.progress.clamp(0.0, 1.0))
                    .desired_width(ui.available_width())
                    .fill(if self.verify_result.as_ref().map(|v| v.ok).unwrap_or(false) { GREEN } else { ACCENT })
                    .text(RichText::new(format!("{:.0}%", self.progress * 100.0)).size(12.0).color(Color32::WHITE)),
            );
        });
        ui.add_space(12.0);

        // Results + detail
        let rows: Vec<Row> = self.rows.values().cloned().collect();
        let solved = rows.iter().filter(|r| r.status == "已解出" || r.status == "已点击").count();
        let _bank_n = rows.iter().filter(|r| r.source == "bank").count();
        let _ai_n = rows.iter().filter(|r| r.source.starts_with("ai")).count();
        let unsolved = rows.iter().filter(|r| r.status == "未解出").count();
        let _verified = self.verify_result.as_ref().map(|v| v.verified).unwrap_or(0);
        let avail_h = ui.available_height();
        let table_h = (avail_h - 214.0).max(190.0);

        ui.columns(2, |cols| {
            // Left: live table
            card_frame().show(&mut cols[0], |ui| {
                ui.set_min_width(ui.available_width());
                ui.horizontal(|ui| {
                    ui.label(RichText::new("题目与作答结果").size(16.0).strong().color(TEXT));
                    ui.label(RichText::new(format!("{} 题 · 已解 {} · 未解 {}", rows.len(), solved, unsolved)).size(12.0).color(MUTED));
                });
                ui.add_space(4.0);
                if rows.is_empty() {
                    ui.add_space(24.0);
                    ui.vertical_centered(|ui| {
                        ui.label(RichText::new("还没有题目").size(16.0).color(MUTED));
                        ui.add_space(4.0);
                        ui.label(RichText::new("打开天天乐学并进入选择题练习，然后点击「一键智能答题」或「仅扫描」。").size(12.5).color(FAINT));
                        ui.add_space(24.0);
                    });
                } else {
                    egui::ScrollArea::vertical().id_source("smart_rows").auto_shrink([false, false]).max_height(table_h).show(ui, |ui| {
                        egui::Grid::new("smart_table").num_columns(5).spacing([10.0, 7.0]).show(ui, |ui| {
                            ui.label(RichText::new("题号").size(11.5).color(FAINT));
                            ui.label(RichText::new("题干").size(11.5).color(FAINT));
                            ui.label(RichText::new("答案").size(11.5).color(FAINT));
                            ui.label(RichText::new("来源").size(11.5).color(FAINT));
                            ui.label(RichText::new("校验").size(11.5).color(FAINT));
                            ui.end_row();
                            for row in &rows {
                                let sel = self.selected_row == Some(row.q);
                                if ui.selectable_label(sel, RichText::new(format!("Q{}", row.q)).size(13.0).strong().color(if sel { ACCENT_LIGHT } else { TEXT })).clicked() {
                                    self.selected_row = Some(row.q);
                                }
                                ui.label(RichText::new(truncate_chars(&row.stem, 26)).size(12.5).color(TEXT));
                                let ans_color = match row.status.as_str() {
                                    "已解出" | "已点击" => GREEN,
                                    "未解出" | "选项未找到" => RED,
                                    _ => FAINT,
                                };
                                ui.label(RichText::new(if row.answer.is_empty() { "—".to_string() } else { row.answer.clone() }).size(14.0).strong().color(ans_color));
                                let (src_text, src_color) = source_label(&row.source);
                                ui.label(RichText::new(src_text).size(12.0).color(src_color));
                                let (vt, vc) = verify_label(&row.verify, &row.status);
                                ui.label(RichText::new(vt).size(12.0).color(vc));
                                ui.end_row();
                            }
                        });
                    });
                }
            });

            // Right: detail of selected question
            card_frame().show(&mut cols[1], |ui| {
                ui.set_min_width(ui.available_width());
                ui.horizontal(|ui| {
                    ui.label(RichText::new("题目详情").size(16.0).strong().color(TEXT));
                    if let Some(vr) = &self.verify_result {
                        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                            chip(ui, &format!("落盘校验 {}/{}", vr.verified, vr.total), if vr.ok { GREEN } else { AMBER });
                        });
                    }
                });
                ui.add_space(4.0);
                let selected = self.selected_row.and_then(|q| self.rows.get(&q).cloned());
                match selected {
                    None => {
                        ui.add_space(24.0);
                        ui.label(RichText::new("点击左侧题号查看题干、选项与解析。").size(13.0).color(FAINT));
                    }
                    Some(row) => {
                        egui::ScrollArea::vertical().id_source("smart_detail").auto_shrink([false, false]).max_height(table_h + 60.0).show(ui, |ui| {
                            ui.horizontal_wrapped(|ui| {
                                chip(ui, &format!("Q{}", row.q), ACCENT_LIGHT);
                                let (src_text, src_color) = source_label(&row.source);
                                if row.source != "none" {
                                    chip(ui, src_text, src_color);
                                }
                                let (vt, vc) = verify_label(&row.verify, &row.status);
                                chip(ui, vt, vc);
                            });
                            ui.add_space(8.0);
                            ui.label(RichText::new(&row.stem).size(15.0).color(TEXT));
                            ui.add_space(8.0);
                            for opt in &row.options {
                                let is_pick = !row.pick.is_empty() && norm_text(&option_body_rs(opt)) == norm_text(&row.pick);
                                let color = if is_pick { GREEN } else { MUTED };
                                let prefix = if is_pick { "√  " } else { "    " };
                                ui.horizontal(|ui| {
                                    ui.label(RichText::new(prefix).size(13.0).color(color));
                                    ui.label(RichText::new(opt).size(13.5).color(if is_pick { Color32::from_rgb(167, 243, 208) } else { TEXT }));
                                });
                            }
                            ui.add_space(8.0);
                            if !row.reason.is_empty() {
                                ui.label(RichText::new(format!("未解出原因：{}", row.reason)).size(12.5).color(AMBER));
                                ui.add_space(4.0);
                            }
                            if !row.explanation.is_empty() {
                                egui::Frame::none().fill(Color32::from_rgb(16, 36, 42)).rounding(egui::Rounding::same(10.0)).inner_margin(egui::Margin::same(12.0)).show(ui, |ui| {
                                    ui.set_min_width(ui.available_width());
                                    ui.label(RichText::new("解析").size(12.0).strong().color(CYAN));
                                    ui.add_space(3.0);
                                    ui.label(RichText::new(&row.explanation).size(13.5).color(TEXT));
                                });
                                ui.add_space(8.0);
                            }
                            if !row.mnemonic.is_empty() {
                                egui::Frame::none().fill(Color32::from_rgb(31, 26, 53)).rounding(egui::Rounding::same(10.0)).inner_margin(egui::Margin::same(12.0)).show(ui, |ui| {
                                    ui.set_min_width(ui.available_width());
                                    ui.label(RichText::new("速记").size(12.0).strong().color(Color32::from_rgb(196, 181, 253)));
                                    ui.add_space(3.0);
                                    ui.label(RichText::new(&row.mnemonic).size(13.5).color(TEXT));
                                });
                                ui.add_space(8.0);
                            }
                            if !row.file.is_empty() {
                                ui.label(RichText::new(format!("落盘文件：{}", row.file)).size(11.5).color(FAINT));
                            }
                            if row.no_write {
                                ui.label(RichText::new("本次点击后无落盘变化：客户端认为该选项原本已被选中。").size(11.5).color(AMBER));
                            }
                            if !row.verify_msg.is_empty() {
                                ui.label(RichText::new(&row.verify_msg).size(11.5).color(MUTED));
                            }
                        });
                    }
                }
            });
        });
        ui.add_space(12.0);

        // Logs + report actions
        card_frame().show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.label(RichText::new("Agent 日志").size(15.0).strong().color(TEXT));
                ui.label(RichText::new(format!("{} 条", self.logs.len())).size(11.5).color(FAINT));
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if self.last_report.is_some() && ghost_button(ui, "打开报告", 88.0).clicked() {
                        if let Some(p) = self.last_report.clone() {
                            self.open_path(&p);
                        }
                    }
                    if let Some(p) = &self.last_report {
                        ui.label(RichText::new(truncate_chars(p, 46)).size(11.0).color(FAINT));
                    }
                });
            });
            ui.add_space(2.0);
            egui::ScrollArea::vertical().id_source("agent_logs").auto_shrink([false, false]).max_height(132.0).stick_to_bottom(true).show(ui, |ui| {
                for item in &self.logs {
                    let color = match item.level {
                        LogLevel::Info => Color32::from_rgb(158, 178, 208),
                        LogLevel::Success => GREEN,
                        LogLevel::Warn => AMBER,
                        LogLevel::Error => RED,
                    };
                    let mark = match item.level {
                        LogLevel::Info => "·",
                        LogLevel::Success => "√",
                        LogLevel::Warn => "!",
                        LogLevel::Error => "×",
                    };
                    ui.label(RichText::new(format!("{}  {}", mark, item.text)).size(12.0).color(color));
                }
            });
        });
    }

    // ------------------------------------------------------------------ bank
    fn render_bank(&mut self, ui: &mut egui::Ui) {
        let Some(bank) = self.bank.clone() else {
            card_frame().show(ui, |ui| {
                ui.label(RichText::new("题库尚未加载。请确认 Python Agent 已连接，或点击下方按钮重建题库。").color(MUTED));
                if ghost_button(ui, "重建题库", 110.0).clicked() {
                    self.rebuild_bank();
                }
            });
            return;
        };
        // Toolbar
        card_frame().show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.label(RichText::new(format!("{} 题", bank.stats.questions)).size(18.0).strong().color(TEXT));
                ui.label(RichText::new(format!("覆盖 {} 份练习卷 · 含解析 {} 题 · 去重题干 {}", bank.stats.question_papers, bank.stats.explained, bank.stats.unique_stems)).size(12.5).color(MUTED));
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if ghost_button(ui, "重建题库", 92.0).clicked() {
                        self.rebuild_bank();
                    }
                    ui.add(egui::TextEdit::singleline(&mut self.bank_search).hint_text("搜索题干或选项…").desired_width(230.0));
                });
            });
        });
        ui.add_space(12.0);
        let avail_h = ui.available_height();
        let query = self.bank_search.trim().to_lowercase();
        let results: Vec<(usize, usize)> = if query.is_empty() {
            Vec::new()
        } else {
            let mut out = Vec::new();
            for (pi, p) in bank.papers.iter().enumerate() {
                for (qi, q) in p.questions.iter().enumerate() {
                    if q.stem.to_lowercase().contains(&query) || q.options.iter().any(|o| o.to_lowercase().contains(&query)) || q.explanation.to_lowercase().contains(&query) {
                        out.push((pi, qi));
                    }
                }
            }
            out
        };
        let searching = !query.is_empty();
        let paper = bank.papers.get(self.bank_paper).cloned().unwrap_or_default();
        let question = if searching {
            None
        } else {
            paper.questions.get(self.bank_q).cloned()
        };
        let selected_search_q: Option<(usize, usize)> = if searching {
            // Keep showing the last explicitly selected search result via bank_paper/bank_q.
            Some((self.bank_paper, self.bank_q))
        } else {
            None
        };
        let _ = selected_search_q;

        ui.columns(3, |cols| {
            // Papers list
            card_frame().show(&mut cols[0], |ui| {
                ui.set_min_width(ui.available_width());
                ui.label(RichText::new("试卷列表").size(15.0).strong().color(TEXT));
                ui.add_space(4.0);
                egui::ScrollArea::vertical().id_source("bank_papers").auto_shrink([false, false]).max_height(avail_h - 80.0).show(ui, |ui| {
                    for (pi, p) in bank.papers.iter().enumerate() {
                        let selected = pi == self.bank_paper && !searching;
                        let fill = if selected { Color32::from_rgb(32, 48, 82) } else { CARD_ALT };
                        let resp = egui::Frame::none().fill(fill).rounding(egui::Rounding::same(10.0)).inner_margin(egui::Margin::same(11.0)).stroke(Stroke::new(1.0, if selected { ACCENT } else { BORDER })).show(ui, |ui| {
                            ui.set_min_width(ui.available_width());
                            ui.horizontal(|ui| {
                                ui.label(RichText::new(&p.id).size(13.5).strong().color(if selected { ACCENT_LIGHT } else { TEXT }));
                                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                    ui.label(RichText::new(format!("{} 题", p.count)).size(11.5).color(MUTED));
                                });
                            });
                            ui.add_space(2.0);
                            ui.label(RichText::new(truncate_chars(&p.title, 26)).size(11.5).color(MUTED));
                            let exp = p.questions.iter().filter(|q| !q.explanation.is_empty()).count();
                            let tag = if p.kind == "answers_only" { "仅答案存档".to_string() } else if exp > 0 { format!("含解析 {}", exp) } else { "无解析".to_string() };
                            ui.label(RichText::new(tag).size(11.0).color(if exp > 0 { GREEN } else { FAINT }));
                        }).response.interact(Sense::click()).on_hover_cursor(egui::CursorIcon::PointingHand);
                        if resp.clicked() {
                            self.bank_paper = pi;
                            self.bank_q = 0;
                            self.bank_search.clear();
                        }
                        ui.add_space(2.0);
                    }
                });
            });

            // Question list
            card_frame().show(&mut cols[1], |ui| {
                ui.set_min_width(ui.available_width());
                if searching {
                    ui.label(RichText::new(format!("搜索结果 · {} 题", results.len())).size(15.0).strong().color(TEXT));
                } else {
                    ui.label(RichText::new(format!("{} · 题目", paper.id)).size(15.0).strong().color(TEXT));
                }
                ui.add_space(4.0);
                egui::ScrollArea::vertical().id_source("bank_questions").auto_shrink([false, false]).max_height(avail_h - 80.0).show(ui, |ui| {
                    if searching {
                        if results.is_empty() {
                            ui.label(RichText::new("没有找到匹配的题目。").size(13.0).color(FAINT));
                        }
                        for (pi, qi) in &results {
                            let p = &bank.papers[*pi];
                            let q = &p.questions[*qi];
                            let selected = *pi == self.bank_paper && *qi == self.bank_q;
                            let label = format!("{} · Q{}  {}", p.id, q.q, truncate_chars(&q.stem, 15));
                            if ui.selectable_label(selected, RichText::new(label).size(12.5).color(if selected { ACCENT_LIGHT } else { TEXT })).clicked() {
                                self.bank_paper = *pi;
                                self.bank_q = *qi;
                            }
                        }
                    } else if paper.questions.is_empty() {
                        ui.add_space(10.0);
                        ui.label(RichText::new("这份记录只保留了答案字母，没有保存题干扫描。").size(12.5).color(MUTED));
                    } else {
                        for (qi, q) in paper.questions.iter().enumerate() {
                            let selected = qi == self.bank_q;
                            let label = format!("Q{:<3}  {}", q.q, truncate_chars(&q.stem, 15));
                            if ui.selectable_label(selected, RichText::new(label).size(12.5).color(if selected { ACCENT_LIGHT } else { TEXT })).clicked() {
                                self.bank_q = qi;
                            }
                        }
                    }
                });
            });

            // Detail
            card_frame().show(&mut cols[2], |ui| {
                ui.set_min_width(ui.available_width());
                if searching {
                    // Show the selected search hit, falling back to the first result.
                    let hit = if results.contains(&(self.bank_paper, self.bank_q)) {
                        Some((self.bank_paper, self.bank_q))
                    } else {
                        results.first().copied()
                    };
                    match hit {
                        Some((pi, qi)) => {
                            let p = &bank.papers[pi];
                            let q = &p.questions[qi];
                            bank_detail(ui, p, q, avail_h - 80.0);
                        }
                        None => {
                            ui.label(RichText::new("没有可显示的题目。").color(FAINT));
                        }
                    }
                } else if paper.questions.is_empty() {
                    ui.label(RichText::new(format!("{} · 答案存档", paper.title)).size(15.0).strong().color(TEXT));
                    ui.add_space(8.0);
                    ui.label(RichText::new("当天只保存了答案字母，没有题干与选项，因此无法按题干检索。").size(12.5).color(MUTED));
                    ui.add_space(8.0);
                    let mut keys: Vec<i64> = paper.answers.keys().filter_map(|k| k.parse::<i64>().ok()).collect();
                    keys.sort();
                    egui::ScrollArea::vertical().id_source("answers_only").auto_shrink([false, false]).show(ui, |ui| {
                        egui::Grid::new("answers_only_grid").num_columns(6).spacing([16.0, 7.0]).show(ui, |ui| {
                            for (i, k) in keys.iter().enumerate() {
                                let a = paper.answers.get(&k.to_string()).cloned().unwrap_or_default();
                                ui.label(RichText::new(format!("Q{:<2}  {}", k, a)).size(13.0).color(TEXT));
                                if (i + 1) % 6 == 0 {
                                    ui.end_row();
                                }
                            }
                        });
                    });
                } else {
                    match &question {
                        Some(q) => bank_detail(ui, &paper, q, avail_h - 80.0),
                        None => {
                            ui.label(RichText::new("点击左侧题目查看详情。").color(FAINT));
                        }
                    }
                }
            });
        });
    }

    // ------------------------------------------------------------------ toolbox
    fn render_tools(&mut self, ui: &mut egui::Ui) {
        egui::ScrollArea::vertical().id_source("tools_scroll").auto_shrink([false, false]).show(ui, |ui| {
            self.render_tools_inner(ui);
        });
    }

    fn render_tools_inner(&mut self, ui: &mut egui::Ui) {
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
        card_frame().show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.label(RichText::new("工具选项栏").size(16.0).strong().color(TEXT));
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
                if tool_option(ui, self.tool == ToolKind::Edge, opt_w, "E", "Edge 练习兼容", "暂停客户端 · 保护 Edge 窗口 · 关闭后恢复", "进程保护", AMBER).clicked() {
                    self.tool = ToolKind::Edge;
                }
                if tool_option(ui, self.tool == ToolKind::Codec, opt_w, "C", "TTLX 配置解码 / 还原", "解码为文本 · 编辑后还原原格式", "配置编辑", CYAN).clicked() {
                    self.tool = ToolKind::Codec;
                }
            });
        });
        ui.add_space(12.0);

        match self.tool {
            ToolKind::Edge => {
                // ---- Edge guard: hero + status
                ui.columns(2, |cols| {
                    card_frame().show(&mut cols[0], |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.horizontal(|ui| {
                            ui.label(RichText::new("Edge 练习兼容").size(18.0).strong().color(TEXT));
                            chip(ui, "进程级保护", AMBER);
                            chip(ui, "不改文件 / 注册表", GREEN);
                        });
                        ui.add_space(4.0);
                        ui.label(RichText::new("练习时客户端可能会自动关闭 Edge。保护模式会临时暂停 TTStuentExam 练习进程，让你可以正常查阅 Edge；关闭 Edge 后自动恢复练习客户端。").size(12.8).color(MUTED));
                        ui.add_space(10.0);
                        ui.horizontal(|ui| {
                            let (dot, _) = ui.allocate_exact_size(egui::vec2(14.0, 14.0), Sense::hover());
                            let state_color = if guard.active { AMBER } else if self.guard_starting { ACCENT_LIGHT } else { FAINT };
                            ui.painter().circle_filled(dot.center(), 6.0, state_color);
                            let state_text = if guard.active { "保护中" } else if self.guard_starting { "正在切换状态…" } else { "未启动" };
                            ui.label(RichText::new(state_text).size(20.0).strong().color(if guard.active { AMBER } else { TEXT }));
                            if guard.active && guard.elapsed > 0 {
                                ui.label(RichText::new(format!("已持续 {}", fmt_duration(guard.elapsed))).size(12.5).color(MUTED));
                            }
                        });
                        ui.add_space(4.0);
                        if !guard.last_message.is_empty() {
                            ui.label(RichText::new(&guard.last_message).size(12.5).color(if guard.active { ACCENT_LIGHT } else { MUTED }));
                        }
                        ui.add_space(10.0);
                        ui.horizontal(|ui| {
                            let can_start = connected && client_running && !guard.active && !self.guard_starting;
                            ui.add_enabled_ui(can_start, |ui| {
                                if primary_button(ui, if self.guard_starting && !guard.active { "正在启动…" } else { "启动 Edge 练习保护" }, Color32::from_rgb(180, 120, 20), 190.0).clicked() {
                                    start_guard = true;
                                }
                            });
                            if guard.active {
                                ui.add_enabled_ui(!self.guard_starting, |ui| {
                                    if danger_button(ui, "结束保护并恢复客户端", 190.0).clicked() {
                                        stop_guard = true;
                                    }
                                });
                            }
                        });
                        if !client_running && !guard.active {
                            ui.add_space(4.0);
                            ui.label(RichText::new("请先打开天天乐学学生端并进入练习，再启动保护。").size(12.0).color(AMBER));
                        }
                        if guard.active {
                            ui.add_space(4.0);
                            ui.label(RichText::new("保护期间客户端界面与计时会停住，属正常现象；请勿在保护期间答题。").size(12.0).color(AMBER));
                        }
                    });

                    card_frame().show(&mut cols[1], |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.label(RichText::new("保护详情").size(16.0).strong().color(TEXT));
                        ui.add_space(6.0);
                        let pids = if guard.suspended_pids.is_empty() {
                            "无".to_string()
                        } else {
                            guard.suspended_pids.iter().map(|p| p.to_string()).collect::<Vec<_>>().join("、")
                        };
                        info_row(ui, "练习客户端", &format!("{} · {}", if guard.process_name.is_empty() { "TTStuentExam" } else { &guard.process_name }, if guard.active { "已暂停" } else { "未暂停" }), if guard.active { AMBER } else { GREEN });
                        info_row(ui, "已暂停 PID", &pids, if guard.active { AMBER } else { MUTED });
                        info_row(ui, "Edge 可见窗口", &format!("{} 个", guard.edge_windows), if guard.edge_windows > 0 { CYAN } else { MUTED });
                        info_row(ui, "Edge 程序", if guard.edge_exe.is_empty() { "未检测到 msedge.exe" } else { &guard.edge_exe }, if guard.edge_exe.is_empty() { RED } else { MUTED });
                        ui.add_space(8.0);
                        egui::Frame::none().fill(Color32::from_rgb(16, 36, 42)).rounding(egui::Rounding::same(10.0)).inner_margin(egui::Margin::same(12.0)).show(ui, |ui| {
                            ui.set_min_width(ui.available_width());
                            ui.label(RichText::new("工作原理").size(12.0).strong().color(CYAN));
                            ui.add_space(4.0);
                            for line in [
                                "1. 启动时暂停练习客户端 TTStuentExam（仅挂起进程，不修改任何文件 / 注册表 / 考试数据）。",
                                "2. 若 Edge 尚未打开则自动启动；已有 Edge 窗口时直接保护。",
                                "3. 保护期间新出现的练习客户端进程也会被暂停。",
                                "4. 所有 Edge 窗口关闭约 2 秒，或点击「结束保护」，立即恢复被暂停的客户端。",
                            ] {
                                ui.label(RichText::new(line).size(12.0).color(TEXT));
                                ui.add_space(2.0);
                            }
                        });
                    });
                });
                ui.add_space(12.0);
                // ---- guard logs
                card_frame().show(ui, |ui| {
                    ui.set_min_width(ui.available_width());
                    ui.horizontal(|ui| {
                        ui.label(RichText::new("保护日志").size(15.0).strong().color(TEXT));
                        ui.label(RichText::new("进程暂停 / 恢复与 Edge 窗口状态").size(11.5).color(FAINT));
                    });
                    ui.add_space(4.0);
                    if guard.logs.is_empty() {
                        ui.label(RichText::new("暂无保护日志。启动保护后会在这里实时显示。").size(12.5).color(FAINT));
                    } else {
                        egui::ScrollArea::vertical().id_source("guard_logs").auto_shrink([false, false]).max_height(170.0).stick_to_bottom(true).show(ui, |ui| {
                            for entry in &guard.logs {
                                let color = match entry.level.as_str() {
                                    "error" => RED,
                                    "warn" => AMBER,
                                    _ => Color32::from_rgb(158, 178, 208),
                                };
                                ui.horizontal(|ui| {
                                    ui.label(RichText::new(&entry.time).size(12.0).color(FAINT));
                                    ui.label(RichText::new(&entry.text).size(12.5).color(color));
                                });
                            }
                        });
                    }
                });
            }
            ToolKind::Codec => {
                // ---- Codec: hero
                card_frame().show(ui, |ui| {
                    ui.set_min_width(ui.available_width());
                    ui.horizontal_wrapped(|ui| {
                        ui.label(RichText::new("TTLX 配置解码 / 还原").size(18.0).strong().color(TEXT));
                        chip(ui, "BinaryFormatter(List<string>)", CYAN);
                        chip(ui, "自动备份 .bak", GREEN);
                        chip(ui, "写后回读校验", VIOLET);
                    });
                    ui.add_space(4.0);
                    ui.label(RichText::new("把考试数据文件（如 ...\\NET\\3\\Edge）解码成一行一项、可用记事本编辑的文本；改完再还原成原来的封装格式。还原时保留 List<string> 的内部容量与版本，未修改时生成文件与原文件字节级完全一致。").size(12.8).color(MUTED));
                    ui.add_space(3.0);
                    ui.label(RichText::new("封装：UTF-8 BOM → Base64 → gzip → Base64 → .NET BinaryFormatter(List<string>)。仅处理该类型；修改前请确认用途，建议只在练习 / 模拟环境使用。").size(11.5).color(FAINT));
                });
                ui.add_space(12.0);

                // ---- File selection
                card_frame().show(ui, |ui| {
                    ui.set_min_width(ui.available_width());
                    ui.label(RichText::new("选择文件").size(14.0).strong().color(TEXT));
                    ui.add_space(4.0);
                    ui.horizontal(|ui| {
                        let button_w = 96.0 + 132.0 + 22.0;
                        let edit_w = (ui.available_width() - button_w).max(220.0);
                        let resp = ui.add(egui::TextEdit::singleline(&mut self.codec_path).hint_text(r"例如 C:\...\NET\3\Edge 或 Edge.edit.txt").desired_width(edit_w));
                        let enter = resp.lost_focus() && ui.input(|i| i.key_pressed(egui::Key::Enter));
                        if ghost_button(ui, "浏览…", 88.0).clicked() {
                            browse_codec = true;
                        }
                        ui.add_enabled_ui(!self.codec_busy, |ui| {
                            if primary_button(ui, if self.codec_busy { "处理中…" } else { "载入 / 解码" }, ACCENT, 126.0).clicked() {
                                open_codec = true;
                            }
                        });
                        if enter {
                            open_codec = true;
                        }
                    });
                    ui.add_space(2.0);
                    ui.label(RichText::new("也可以直接把文件拖进窗口：编码文件自动解码；.edit.txt 自动进入还原模式。").size(11.5).color(FAINT));
                });
                ui.add_space(12.0);

                if !self.codec_error.is_empty() {
                    egui::Frame::none().fill(Color32::from_rgb(52, 24, 30)).rounding(egui::Rounding::same(12.0)).inner_margin(egui::Margin::same(14.0)).stroke(Stroke::new(1.0, Color32::from_rgb(140, 55, 65))).show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.label(RichText::new(format!("操作失败：{}", self.codec_error)).size(13.0).color(Color32::from_rgb(254, 202, 202)));
                    });
                    ui.add_space(12.0);
                }
                if let Some(res) = self.codec_result.clone() {
                    egui::Frame::none().fill(Color32::from_rgb(16, 46, 40)).rounding(egui::Rounding::same(12.0)).inner_margin(egui::Margin::same(14.0)).stroke(Stroke::new(1.0, Color32::from_rgb(38, 120, 92))).show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.horizontal_wrapped(|ui| {
                            ui.label(RichText::new("还原成功").size(15.0).strong().color(GREEN));
                            chip(ui, if res.byte_identical { "与原文件字节级完全一致" } else { "内容已更新" }, if res.byte_identical { GREEN } else { CYAN });
                            chip(ui, "回读校验通过", GREEN);
                        });
                        ui.add_space(4.0);
                        ui.label(RichText::new(&res.message).size(12.8).color(TEXT));
                        info_row(ui, "写入目标", &res.target, TEXT);
                        info_row(ui, "写入项数", &format!("{} 项 · 容量 {} · 版本 {}", res.count, res.capacity.map(|v| v.to_string()).unwrap_or_else(|| "—".into()), res.version.map(|v| v.to_string()).unwrap_or_else(|| "—".into())), MUTED);
                        match &res.backup {
                            Some(b) => info_row(ui, "原文件备份", b, GREEN),
                            None => info_row(ui, "原文件备份", "目标原本不存在，本次为新建", MUTED),
                        }
                    });
                    ui.add_space(12.0);
                }

                if self.codec_loaded {
                    // ---- Editor + actions
                    let target_exists = std::path::Path::new(&self.codec_target).exists();
                    let backup_path = format!("{}.bak", self.codec_target);
                    let confirm = self.codec_confirm;
                    let busy = self.codec_busy;
                    card_frame().show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.horizontal(|ui| {
                            ui.label(RichText::new("可编辑内容").size(15.0).strong().color(TEXT));
                            ui.label(RichText::new("一行一项 · 空行会被忽略 · 行尾空格会原样保留").size(11.5).color(FAINT));
                            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                let lines = self.codec_text.lines().filter(|l| !l.trim().is_empty()).count();
                                ui.label(RichText::new(format!("当前 {} 行有效项", lines)).size(12.0).color(MUTED));
                            });
                        });
                        ui.add_space(6.0);
                        egui::ScrollArea::both().id_source("codec_editor_scroll").auto_shrink([false, false]).max_height(210.0).show(ui, |ui| {
                            ui.add(
                                egui::TextEdit::multiline(&mut self.codec_text)
                                    .code_editor()
                                    .desired_width(f32::INFINITY)
                                    .desired_rows(10)
                                    .hint_text("解码后的内容会显示在这里，每行一项…"),
                            );
                        });
                        ui.add_space(8.0);
                        if confirm {
                            egui::Frame::none().fill(Color32::from_rgb(52, 38, 18)).rounding(egui::Rounding::same(11.0)).inner_margin(egui::Margin::same(14.0)).stroke(Stroke::new(1.2, AMBER)).show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                ui.label(RichText::new("确认写回原文件？").size(14.5).strong().color(AMBER));
                                ui.add_space(3.0);
                                ui.label(RichText::new(format!("目标：{}", self.codec_target)).size(12.5).color(TEXT));
                                if target_exists {
                                    ui.label(RichText::new(format!("将把编辑后的 {} 行写回目标文件；原文件会先备份为 {}（同名旧备份会被替换），写入后自动回读逐项校验。", self.codec_text.lines().filter(|l| !l.trim().is_empty()).count(), backup_path)).size(12.5).color(TEXT));
                                } else {
                                    ui.label(RichText::new(format!("目标文件尚不存在，将新建 {}（{} 行）。写入后自动回读逐项校验。", self.codec_target, self.codec_text.lines().filter(|l| !l.trim().is_empty()).count())).size(12.5).color(TEXT));
                                }
                                ui.add_space(8.0);
                                ui.horizontal(|ui| {
                                    if primary_button(ui, "确认写回", Color32::from_rgb(180, 120, 20), 130.0).clicked() {
                                        confirm_restore = true;
                                    }
                                    if ghost_button(ui, "取消", 84.0).clicked() {
                                        cancel_confirm = true;
                                    }
                                });
                            });
                            ui.add_space(8.0);
                        }
                        ui.horizontal(|ui| {
                            ui.add_enabled_ui(!busy && !confirm, |ui| {
                                if primary_button(ui, if busy { "正在处理…" } else { "还原并写回" }, Color32::from_rgb(180, 120, 20), 150.0).clicked() {
                                    begin_restore = true;
                                }
                            });
                            ui.label(RichText::new("写回前会二次确认；原文件自动备份为 .bak；写入后重新解码并与编辑内容逐项比对。").size(11.5).color(FAINT));
                        });
                    });
                    ui.add_space(12.0);
                    // ---- Loaded info
                    card_frame().show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.horizontal_wrapped(|ui| {
                            if self.codec_kind == "encoded" {
                                chip(ui, "已解码 · 可编辑", GREEN);
                            } else {
                                chip(ui, "可编辑文本 · 待还原", AMBER);
                            }
                            chip(ui, &format!("{} 项", self.codec_count), ACCENT_LIGHT);
                            if let Some(cap) = self.codec_capacity {
                                chip(ui, &format!("容量 {}", cap), VIOLET);
                            }
                            if let Some(ver) = self.codec_version {
                                chip(ui, &format!("版本 {}", ver), VIOLET);
                            }
                        });
                        ui.add_space(6.0);
                        info_row(ui, "来源文件", &self.codec_source, TEXT);
                        info_row(ui, "还原目标", &self.codec_target, AMBER);
                        info_row(ui, "编辑文本", &self.codec_edit_path, MUTED);
                        if let Some(bak) = &self.codec_backup_edit {
                            info_row(ui, "旧编辑备份", bak, MUTED);
                        }
                        if !self.codec_type_name.is_empty() {
                            ui.label(RichText::new(format!("类型：{}", self.codec_type_name)).size(11.0).color(FAINT));
                        }
                    });
                } else if self.codec_error.is_empty() {
                    card_frame().show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.add_space(10.0);
                        ui.vertical_centered(|ui| {
                            ui.label(RichText::new("尚未载入配置文件").size(16.0).color(MUTED));
                            ui.add_space(4.0);
                            ui.label(RichText::new("点击「浏览…」选择文件，或把 TTLX 配置文件 / .edit.txt 直接拖进窗口。").size(12.5).color(FAINT));
                            ui.add_space(4.0);
                            ui.label(RichText::new("解码不会改动原文件；只有点击「还原并写回」并确认后才会写入目标。").size(12.0).color(FAINT));
                        });
                        ui.add_space(10.0);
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

    // ------------------------------------------------------------------ settings
    fn render_settings(&mut self, ui: &mut egui::Ui) {
        let mut save_clicked = false;
        let mut test_clicked = false;
        egui::ScrollArea::vertical().id_source("settings_scroll").auto_shrink([false, false]).show(ui, |ui| {
            card_frame().show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                ui.horizontal(|ui| {
                    ui.label(RichText::new("AI 模型").size(17.0).strong().color(TEXT));
                    chip(ui, "OpenAI 兼容接口", CYAN);
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if ghost_button(ui, "DeepSeek 预设", 112.0).clicked() {
                            self.cfg_provider = "deepseek".into();
                            self.cfg_base_url = "https://api.deepseek.com/v1".into();
                            self.cfg_model = "deepseek-chat".into();
                        }
                        if ghost_button(ui, "Ollama 本地预设", 132.0).clicked() {
                            self.cfg_provider = "ollama".into();
                            self.cfg_base_url = "http://127.0.0.1:11434/v1".into();
                            self.cfg_model = "qwen2.5:7b".into();
                        }
                    });
                });
                ui.add_space(6.0);
                ui.label(RichText::new("题库未命中的题目会调用这里配置的大模型。支持 DeepSeek、OpenAI 及任意 OpenAI 兼容服务（含本地 Ollama / vLLM）。").size(12.5).color(MUTED));
                ui.add_space(10.0);
                egui::Grid::new("ai_settings_grid").num_columns(2).spacing([18.0, 12.0]).show(ui, |ui| {
                    ui.label(RichText::new("服务商").size(13.0).color(MUTED));
                    egui::ComboBox::from_id_source("ai_provider")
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
                    ui.add(egui::TextEdit::singleline(&mut self.cfg_base_url).hint_text("https://api.deepseek.com/v1").desired_width(420.0));
                    ui.end_row();

                    ui.label(RichText::new("模型名称").size(13.0).color(MUTED));
                    ui.add(egui::TextEdit::singleline(&mut self.cfg_model).hint_text("deepseek-chat").desired_width(420.0));
                    ui.end_row();

                    ui.label(RichText::new("API Key").size(13.0).color(MUTED));
                    ui.vertical(|ui| {
                        let hint = if self.cfg_key_set { format!("已保存 {}，留空则保持不变", self.cfg_key_hint) } else { "sk-…（仅保存在本机 data/config.json）".to_string() };
                        ui.add(egui::TextEdit::singleline(&mut self.cfg_api_key).password(true).hint_text(hint).desired_width(420.0));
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
                ui.add_space(10.0);
                ui.horizontal(|ui| {
                    if primary_button(ui, if self.testing_ai { "测试中…" } else { "测试 AI 连接" }, Color32::from_rgb(20, 132, 150), 150.0).clicked() {
                        test_clicked = true;
                    }
                    if primary_button(ui, "保存设置", ACCENT, 124.0).clicked() {
                        save_clicked = true;
                    }
                    if let Some(result) = &self.ai_test {
                        if result["ok"].as_bool().unwrap_or(false) {
                            ui.label(RichText::new(format!("连接成功 · {} ms · 模型回复：{}", result["latency_ms"], result["reply"].as_str().unwrap_or(""))).size(12.5).color(GREEN));
                        } else {
                            ui.label(RichText::new(format!("连接失败：{}", result["error"].as_str().unwrap_or("未知错误"))).size(12.5).color(RED));
                        }
                    }
                });
            });
            ui.add_space(14.0);

            card_frame().show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                ui.label(RichText::new("默认解题策略").size(17.0).strong().color(TEXT));
                ui.add_space(8.0);
                egui::Grid::new("agent_settings_grid").num_columns(2).spacing([18.0, 12.0]).show(ui, |ui| {
                    ui.label(RichText::new("默认模式").size(13.0).color(MUTED));
                    egui::ComboBox::from_id_source("default_mode")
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
                    ui.checkbox(&mut self.cfg_auto, RichText::new("所有题目解出后自动写入客户端（有任何未解题时不会点击）").size(13.0).color(TEXT));
                    ui.end_row();
                });
                ui.add_space(8.0);
                if primary_button(ui, "保存设置", ACCENT, 124.0).clicked() {
                    save_clicked = true;
                }
            });
            ui.add_space(14.0);

            card_frame().show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                ui.label(RichText::new("运行环境").size(17.0).strong().color(TEXT));
                ui.add_space(8.0);
                if let Some(st) = &self.status {
                    info_row(ui, "Python Agent", &format!("v{} · Python {}", st.version, st.python), GREEN);
                    info_row(ui, "Rust 前端", &format!("v{} · egui / eframe 原生桌面", APP_VERSION), ACCENT_LIGHT);
                    info_row(ui, "工作目录", &self.root.to_string_lossy(), MUTED);
                    info_row(ui, "客户端安装目录", &st.client.install_dir, MUTED);
                    info_row(ui, "答题落盘目录", &st.client.answer_root, MUTED);
                    info_row(ui, "历史题库来源", &st.legacy_dir, MUTED);
                    info_row(ui, "32 位落盘解码", if st.saved_reader.available { "可用（TTLX.Model.dll）" } else { &st.saved_reader.message }, if st.saved_reader.available { GREEN } else { AMBER });
                } else {
                    ui.label(RichText::new("正在读取运行环境…").color(MUTED));
                }
                ui.add_space(6.0);
                ui.label(RichText::new("说明：本工具面向练习 / 模拟模式。AI 生成的内容可能存在错误，请以题目解析与官方答案为准。").size(12.0).color(FAINT));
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

    fn render_toast(&mut self, ctx: &egui::Context) {
        let Some(t) = &self.toast else { return };
        let age = t.at.elapsed();
        if age > Duration::from_secs(4) {
            self.toast = None;
            return;
        }
        let (accent, icon) = match t.kind {
            ToastKind::Info => (ACCENT_LIGHT, "i"),
            ToastKind::Success => (GREEN, "√"),
            ToastKind::Warn => (AMBER, "!"),
            ToastKind::Error => (RED, "×"),
        };
        let text = truncate_chars(&t.text, 96);
        egui::Area::new(egui::Id::new("ttlx_toast"))
            .anchor(Align2::RIGHT_BOTTOM, egui::vec2(-26.0, -24.0))
            .order(egui::Order::Foreground)
            .show(ctx, |ui| {
                egui::Frame::none()
                    .fill(Color32::from_rgb(22, 32, 54))
                    .rounding(egui::Rounding::same(12.0))
                    .inner_margin(egui::Margin::symmetric(16.0, 12.0))
                    .stroke(Stroke::new(1.2, accent))
                    .shadow(egui::epaint::Shadow { offset: egui::vec2(0.0, 4.0), blur: 18.0, spread: 0.0, color: Color32::from_black_alpha(120) })
                    .show(ui, |ui| {
                        ui.horizontal(|ui| {
                            ui.label(RichText::new(icon).size(15.0).strong().color(accent));
                            ui.label(RichText::new(text).size(13.0).color(TEXT));
                        });
                    });
            });
        ctx.request_repaint_after(Duration::from_millis(200));
    }
}

impl eframe::App for TtlxApp {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        self.poll_bridge();
        let dropped: Vec<std::path::PathBuf> = ctx.input(|i| i.raw.dropped_files.iter().filter_map(|f| f.path.clone()).collect());
        if let Some(path) = dropped.into_iter().next() {
            self.handle_dropped_file(path);
        }
        if self.connected && !self.running && self.last_refresh.elapsed() > Duration::from_secs(8) {
            self.refresh_status();
            if self.last_runs_refresh.elapsed() > Duration::from_secs(15) {
                self.refresh_runs();
            }
        }
        if self.tab == Tab::Mysql && self.connected && !self.wlks_auto_loaded {
            self.wlks_auto_loaded = true;
            self.refresh_wlks();
        }
        if self.tab == Tab::Ai && self.connected && self.last_ai_refresh.elapsed() > Duration::from_secs(3) {
            self.refresh_ai_calls();
        }
        self.render_sidebar_light(ctx);
        egui::CentralPanel::default()
            .frame(egui::Frame::none().fill(BG).inner_margin(egui::Margin { left: 28.0, right: 28.0, top: 20.0, bottom: 18.0 }))
            .show(ctx, |ui| {
                self.render_header_light(ui);
                ui.add_space(16.0);
                match self.tab {
                    Tab::Overview => self.render_overview_light(ui),
                    Tab::Smart => self.render_smart_light(ui),
                    Tab::Ai => self.render_ai_light(ui),
                    Tab::Mysql => self.render_mysql_light(ui),
                    Tab::Bank => self.render_bank_light(ui),
                    Tab::Tools => self.render_tools_light(ui),
                    Tab::Settings => self.render_settings_light(ui),
                    Tab::About => self.render_about_light(ui),
                }
            });
        self.render_toast_light(ctx);
        let ai_streaming = self.ai_live.as_ref().map(|l| l.status == "streaming").unwrap_or(false);
        if self.running || self.toast.is_some() || self.testing_ai || ai_streaming {
            ctx.request_repaint_after(Duration::from_millis(80));
        } else {
            ctx.request_repaint_after(Duration::from_millis(500));
        }
    }
}

// ---------------------------------------------------------------------- widgets / helpers

fn primary_button(ui: &mut egui::Ui, text: &str, color: Color32, min_width: f32) -> egui::Response {
    ui.add(
        egui::Button::new(RichText::new(text).size(14.0).strong().color(Color32::WHITE))
            .fill(color)
            .stroke(Stroke::NONE)
            .rounding(egui::Rounding::same(10.0))
            .min_size(egui::vec2(min_width, 38.0)),
    )
    .on_hover_cursor(egui::CursorIcon::PointingHand)
}

fn ghost_button(ui: &mut egui::Ui, text: &str, min_width: f32) -> egui::Response {
    ui.add(
        egui::Button::new(RichText::new(text).size(12.5).color(TEXT))
            .fill(CARD_ALT)
            .stroke(Stroke::new(1.0, BORDER))
            .rounding(egui::Rounding::same(9.0))
            .min_size(egui::vec2(min_width, 30.0)),
    )
    .on_hover_cursor(egui::CursorIcon::PointingHand)
}

fn small_action(ui: &mut egui::Ui, text: &str, enabled: bool) -> egui::Response {
    ui.add_enabled(
        enabled,
        egui::Button::new(RichText::new(text).size(12.5).color(TEXT))
            .fill(CARD_ALT)
            .stroke(Stroke::new(1.0, BORDER))
            .rounding(egui::Rounding::same(8.0))
            .min_size(egui::vec2(82.0, 30.0)),
    )
}

fn danger_button(ui: &mut egui::Ui, text: &str, min_width: f32) -> egui::Response {
    ui.add(
        egui::Button::new(RichText::new(text).size(14.0).strong().color(Color32::WHITE))
            .fill(Color32::from_rgb(185, 58, 72))
            .stroke(Stroke::NONE)
            .rounding(egui::Rounding::same(10.0))
            .min_size(egui::vec2(min_width, 38.0)),
    )
    .on_hover_cursor(egui::CursorIcon::PointingHand)
}

fn tool_option(
    ui: &mut egui::Ui,
    selected: bool,
    width: f32,
    icon: &str,
    title: &str,
    subtitle: &str,
    badge: &str,
    color: Color32,
) -> egui::Response {
    let (rect, resp) = ui.allocate_exact_size(egui::vec2(width, 76.0), Sense::click());
    let resp = resp.on_hover_cursor(egui::CursorIcon::PointingHand);
    let bg = if selected {
        Color32::from_rgb(27, 42, 72)
    } else if resp.hovered() {
        Color32::from_rgb(28, 40, 65)
    } else {
        CARD_ALT
    };
    ui.painter().rect_filled(rect, egui::Rounding::same(12.0), bg);
    ui.painter().rect_stroke(rect, egui::Rounding::same(12.0), Stroke::new(if selected { 1.6_f32 } else { 1.0_f32 }, if selected { color } else { BORDER }));
    let icon_rect = egui::Rect::from_min_size(rect.min + egui::vec2(14.0, 16.0), egui::vec2(44.0, 44.0));
    ui.painter().rect_filled(icon_rect, egui::Rounding::same(11.0), Color32::from_rgba_unmultiplied(color.r(), color.g(), color.b(), if selected { 46 } else { 24 }));
    ui.painter().text(icon_rect.center(), Align2::CENTER_CENTER, icon, FontId::new(if icon == "{}" { 16.0_f32 } else { 19.0_f32 }, FontFamily::Proportional), color);
    ui.painter().text(rect.min + egui::vec2(72.0, 25.0), Align2::LEFT_CENTER, title, FontId::new(16.0_f32, FontFamily::Proportional), TEXT);
    ui.painter().text(rect.min + egui::vec2(72.0, 48.0), Align2::LEFT_CENTER, subtitle, FontId::new(11.5_f32, FontFamily::Proportional), MUTED);
    let tag = if selected { "已选择" } else { badge };
    ui.painter().text(rect.max - egui::vec2(14.0, 18.0), Align2::RIGHT_CENTER, tag, FontId::new(11.0_f32, FontFamily::Proportional), if selected { color } else { FAINT });
    resp
}

fn fmt_duration(seconds: u64) -> String {
    let h = seconds / 3600;
    let m = (seconds % 3600) / 60;
    let s = seconds % 60;
    if h > 0 {
        format!("{:02}:{:02}:{:02}", h, m, s)
    } else {
        format!("{:02}:{:02}", m, s)
    }
}

fn stat_card(ui: &mut egui::Ui, label: &str, value: &str, sub: &str, color: Color32) {
    card_frame().show(ui, |ui| {
        ui.set_min_width(ui.available_width());
        ui.horizontal(|ui| {
            ui.label(RichText::new(label).size(12.5).color(MUTED));
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                let (dot, _) = ui.allocate_exact_size(egui::vec2(8.0, 8.0), Sense::hover());
                ui.painter().circle_filled(dot.center(), 4.0, color);
            });
        });
        ui.add_space(4.0);
        ui.label(RichText::new(value).size(30.0).strong().color(TEXT));
        ui.add_space(1.0);
        ui.label(RichText::new(sub).size(11.5).color(FAINT));
    });
}

fn info_row(ui: &mut egui::Ui, label: &str, value: &str, value_color: Color32) {
    ui.horizontal(|ui| {
        ui.add_sized([92.0, 22.0], egui::Label::new(RichText::new(label).size(12.5).color(FAINT)));
        ui.add(egui::Label::new(RichText::new(truncate_chars(value, 70)).size(12.8).color(value_color)).wrap());
    });
}

fn bank_detail(ui: &mut egui::Ui, paper: &Paper, q: &Question, max_height: f32) {
    egui::ScrollArea::vertical().id_source("bank_detail_scroll").auto_shrink([false, false]).max_height(max_height.max(160.0)).show(ui, |ui| {
        ui.horizontal_wrapped(|ui| {
            chip(ui, &format!("Q{}", q.q), ACCENT_LIGHT);
            chip(ui, &paper.id, VIOLET);
            chip(ui, &format!("答案 {}", q.answer), GREEN);
        });
        ui.add_space(8.0);
        ui.label(RichText::new(&q.stem).size(15.0).color(TEXT));
        ui.add_space(8.0);
        for opt in &q.options {
            let is_pick = norm_text(&option_body_rs(opt)) == norm_text(&q.pick);
            ui.horizontal(|ui| {
                ui.label(RichText::new(if is_pick { "√  " } else { "    " }).size(13.0).color(GREEN));
                ui.label(RichText::new(opt).size(13.5).color(if is_pick { Color32::from_rgb(167, 243, 208) } else { TEXT }));
            });
        }
        ui.add_space(8.0);
        if q.explanation.is_empty() && q.mnemonic.is_empty() {
            ui.label(RichText::new("这道题暂未收录解析与口诀。").size(12.5).color(FAINT));
        }
        if !q.explanation.is_empty() {
            egui::Frame::none().fill(Color32::from_rgb(16, 36, 42)).rounding(egui::Rounding::same(10.0)).inner_margin(egui::Margin::same(12.0)).show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                ui.label(RichText::new("解析").size(12.0).strong().color(CYAN));
                ui.add_space(3.0);
                ui.label(RichText::new(&q.explanation).size(13.5).color(TEXT));
            });
            ui.add_space(8.0);
        }
        if !q.mnemonic.is_empty() {
            egui::Frame::none().fill(Color32::from_rgb(31, 26, 53)).rounding(egui::Rounding::same(10.0)).inner_margin(egui::Margin::same(12.0)).show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                ui.label(RichText::new("速记").size(12.0).strong().color(Color32::from_rgb(196, 181, 253)));
                ui.add_space(3.0);
                ui.label(RichText::new(&q.mnemonic).size(13.5).color(TEXT));
            });
        }
        ui.add_space(8.0);
        ui.label(RichText::new(format!("来源：{} · {}", paper.title, paper.subject)).size(11.5).color(FAINT));
    });
}

fn truncate_chars(s: &str, max: usize) -> String {
    let flat = s.replace(['\n', '\r'], " ");
    let count = flat.chars().count();
    if count <= max {
        return flat;
    }
    let mut out: String = flat.chars().take(max).collect();
    out.push('…');
    out
}

fn option_body_rs(s: &str) -> String {
    let t = s.trim();
    let mut chars = t.chars().peekable();
    let first = chars.peek().copied();
    if let Some(c) = first {
        if "ABCDＡＢＣＤ".contains(c) {
            chars.next();
            while let Some(&n) = chars.peek() {
                if n.is_whitespace() || ".．、:：".contains(n) {
                    chars.next();
                } else {
                    break;
                }
            }
            return chars.collect::<String>().trim().to_string();
        }
    }
    t.to_string()
}

fn norm_text(s: &str) -> String {
    s.chars()
        .filter(|c| !c.is_whitespace() && !"（）()【】[]〔〕\"'“”‘’".contains(*c))
        .collect::<String>()
        .to_lowercase()
}

fn mode_label(mode: &str) -> &'static str {
    match mode {
        "bank_only" => "仅本地题库",
        "ai_only" => "仅 AI 解题",
        _ => "题库优先 + AI 补漏",
    }
}

fn source_label(source: &str) -> (&'static str, Color32) {
    match source {
        "bank" => ("题库", VIOLET),
        "ai" => ("AI", CYAN),
        "ai-cache" => ("AI 缓存", Color32::from_rgb(96, 165, 250)),
        "none" => ("—", FAINT),
        _ => ("—", FAINT),
    }
}

fn verify_label(status: &str, row_status: &str) -> (&'static str, Color32) {
    match status {
        "ok" => ("一致", GREEN),
        "ok_already_selected" => ("一致*", GREEN),
        "mismatch" | "mismatch_prior" => ("不一致", RED),
        "missing_file" => ("文件缺失", RED),
        "option_not_found" => ("选项缺失", RED),
        "unverified_no_write" => ("待确认", AMBER),
        "not_attempted" => ("未作答", AMBER),
        "missing_answer" => ("缺答案", AMBER),
        "" => match row_status {
            "已解出" => ("待校验", MUTED),
            "未解出" => ("未解出", RED),
            "已扫描" => ("已扫描", MUTED),
            "已点击" => ("待校验", ACCENT_LIGHT),
            _ => ("—", FAINT),
        },
        _ => ("—", FAINT),
    }
}

fn run_status_text(status: &str) -> &'static str {
    match status {
        "verified" => "全部校验通过",
        "verify_incomplete" => "校验未完全通过",
        "needs_attention" => "有待处理题目",
        "solved" => "已解题",
        "cancelled" => "已取消",
        "error" => "出错",
        _ => "进行中",
    }
}

fn run_status_color(status: &str) -> Color32 {
    match status {
        "verified" => GREEN,
        "needs_attention" => AMBER,
        "verify_incomplete" | "error" => RED,
        "cancelled" => MUTED,
        "solved" => CYAN,
        _ => ACCENT_LIGHT,
    }
}

include!("light_ui.rs");
include!("light_ui_kit.rs");
include!("light_ui_smart.rs");
include!("light_ui_pages.rs");
include!("light_ui_tools.rs");
include!("light_ui_flat.rs");
include!("light_ui_ai.rs");
include!("light_ui_mysql.rs");
include!("light_ui_mysql_ui.rs");
