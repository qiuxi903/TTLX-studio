//! Typed views of the JSON payloads returned by the Python agent.

use serde::Deserialize;
use std::collections::HashMap;

#[derive(Deserialize, Clone, Default, Debug)]
pub struct BankStats {
    #[serde(default)]
    pub papers: u32,
    #[serde(default)]
    pub question_papers: u32,
    #[serde(default)]
    pub questions: u32,
    #[serde(default)]
    pub unique_stems: u32,
    #[serde(default)]
    pub explained: u32,
    #[serde(default)]
    pub conflicts: u32,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct Question {
    #[serde(default)]
    pub q: i64,
    #[serde(default)]
    pub stem: String,
    #[serde(default)]
    pub options: Vec<String>,
    #[serde(default)]
    pub answer: String,
    #[serde(default)]
    pub pick: String,
    #[serde(default)]
    pub explanation: String,
    #[serde(default)]
    pub mnemonic: String,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct Paper {
    #[serde(default)]
    pub id: String,
    #[serde(default)]
    pub title: String,
    #[serde(default)]
    pub date: String,
    #[serde(default)]
    pub subject: String,
    #[serde(default)]
    pub kind: String,
    #[serde(default)]
    pub count: u32,
    #[serde(default)]
    pub sources: Vec<String>,
    #[serde(default)]
    pub questions: Vec<Question>,
    #[serde(default)]
    pub answers: HashMap<String, String>,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct BankData {
    #[serde(default)]
    pub stats: BankStats,
    #[serde(default)]
    pub built_at: Option<String>,
    #[serde(default)]
    pub papers: Vec<Paper>,
    #[serde(default)]
    pub conflicts: u32,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct PaperDir {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub path: String,
    #[serde(default)]
    pub mtime_text: String,
    #[serde(default)]
    pub files: u32,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct ClientStatus {
    #[serde(default)]
    pub running: bool,
    #[serde(default)]
    pub hwnd: u64,
    #[serde(default)]
    pub pid: u32,
    #[serde(default)]
    pub title: String,
    #[serde(default)]
    pub installed: bool,
    #[serde(default)]
    pub install_dir: String,
    #[serde(default)]
    pub model_dll: bool,
    #[serde(default)]
    pub answer_root: String,
    #[serde(default)]
    pub answer_root_exists: bool,
    #[serde(default)]
    pub paper_dirs: Vec<PaperDir>,
    #[serde(default)]
    pub latest_paper: Option<PaperDir>,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct AiUsage {
    #[serde(default)]
    pub calls: u64,
    #[serde(default)]
    pub ok: u64,
    #[serde(default)]
    pub errors: u64,
    #[serde(default)]
    pub prompt_tokens: u64,
    #[serde(default)]
    pub completion_tokens: u64,
    #[serde(default)]
    pub reasoning_tokens: u64,
    #[serde(default)]
    pub total_tokens: u64,
    #[serde(default)]
    pub cost: f64,
    #[serde(default)]
    pub latency_ms: u64,
    #[serde(default)]
    pub avg_latency_ms: u64,
    #[serde(default)]
    pub today_calls: u64,
    #[serde(default)]
    pub today_tokens: u64,
    #[serde(default)]
    pub today_cost: f64,
    #[serde(default)]
    pub models: u64,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct AiStatus {
    #[serde(default)]
    pub ready: bool,
    #[serde(default)]
    pub provider: String,
    #[serde(default)]
    pub base_url: String,
    #[serde(default)]
    pub model: String,
    #[serde(default)]
    pub api_key_set: bool,
    #[serde(default)]
    pub api_key_hint: String,
    #[serde(default)]
    pub site_id: String,
    #[serde(default)]
    pub site_name: String,
    #[serde(default)]
    pub sites: u64,
    #[serde(default)]
    pub usage: AiUsage,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct AiKey {
    #[serde(default)]
    pub id: String,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub api_key_set: bool,
    #[serde(default)]
    pub api_key_hint: String,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct AiModel {
    #[serde(default)]
    pub id: String,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub price_in: f64,
    #[serde(default)]
    pub price_out: f64,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct AiSite {
    #[serde(default)]
    pub id: String,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub provider: String,
    #[serde(default)]
    pub base_url: String,
    #[serde(default)]
    pub active_key: String,
    #[serde(default)]
    pub keys: Vec<AiKey>,
    #[serde(default)]
    pub models: Vec<AiModel>,
    #[serde(default)]
    pub default_model: String,
    #[serde(default)]
    pub temperature: f64,
    #[serde(default)]
    pub timeout: f64,
    #[serde(default)]
    pub max_retries: i64,
    #[serde(default)]
    pub stream: bool,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct AiConfig {
    #[serde(default)]
    pub active_site: String,
    #[serde(default)]
    pub sites: Vec<AiSite>,
    #[serde(default)]
    pub provider: String,
    #[serde(default)]
    pub base_url: String,
    #[serde(default)]
    pub model: String,
    #[serde(default)]
    pub api_key_set: bool,
    #[serde(default)]
    pub api_key_hint: String,
    #[serde(default)]
    pub price_in: f64,
    #[serde(default)]
    pub price_out: f64,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct AiCallRecord {
    #[serde(default)]
    pub id: i64,
    #[serde(default)]
    pub call_id: String,
    #[serde(default)]
    pub started_at: String,
    #[serde(default)]
    pub finished_at: String,
    #[serde(default)]
    pub site_id: String,
    #[serde(default)]
    pub site_name: String,
    #[serde(default)]
    pub model: String,
    #[serde(default)]
    pub purpose: String,
    #[serde(default)]
    pub status: String,
    #[serde(default)]
    pub error: String,
    #[serde(default)]
    pub latency_ms: u64,
    #[serde(default)]
    pub first_token_ms: Option<u64>,
    #[serde(default)]
    pub prompt_tokens: u64,
    #[serde(default)]
    pub completion_tokens: u64,
    #[serde(default)]
    pub reasoning_tokens: u64,
    #[serde(default)]
    pub total_tokens: u64,
    #[serde(default)]
    pub cost: f64,
    #[serde(default)]
    pub usage_estimated: bool,
    #[serde(default)]
    pub reasoning_chars: u64,
    #[serde(default)]
    pub content_chars: u64,
    #[serde(default)]
    pub request_preview: String,
    #[serde(default)]
    pub reasoning_text: String,
    #[serde(default)]
    pub content_text: String,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct AiCallsResponse {
    #[serde(default)]
    pub items: Vec<AiCallRecord>,
    #[serde(default)]
    pub total: u64,
    #[serde(default)]
    pub stats: AiUsage,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct SavedReaderStatus {
    #[serde(default)]
    pub available: bool,
    #[serde(default)]
    pub message: String,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct AgentStatus {
    #[serde(default)]
    pub version: String,
    #[serde(default)]
    pub python: String,
    #[serde(default)]
    pub platform: String,
    #[serde(default)]
    pub client: ClientStatus,
    #[serde(default)]
    pub ai: AiStatus,
    #[serde(default)]
    pub saved_reader: SavedReaderStatus,
    #[serde(default)]
    pub legacy_dir: String,
    #[serde(default)]
    pub legacy_exists: bool,
    #[serde(default)]
    pub current_run_id: Option<String>,
    #[serde(default)]
    pub edge_guard: EdgeGuardStatus,
    #[serde(default)]
    pub clients: ClientFlags,
    #[serde(default)]
    pub storage: StorageStatus,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct StorageStatus {
    #[serde(default)]
    pub engine: String,
    #[serde(default)]
    pub path: String,
    #[serde(default)]
    pub exists: bool,
    #[serde(default)]
    pub schema_version: Option<String>,
    #[serde(default)]
    pub migrated_at: Option<String>,
    #[serde(default)]
    pub backups: u32,
    #[serde(default)]
    pub bytes: u64,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct ClientFlags {
    #[serde(default)]
    pub ttlx_running: bool,
    #[serde(default)]
    pub ttlx_pid: u32,
    #[serde(default)]
    pub ttlx_name: String,
    #[serde(default)]
    pub wlks_running: bool,
    #[serde(default)]
    pub wlks_pid: u32,
    #[serde(default)]
    pub wlks_name: String,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct GuardLog {
    #[serde(default)]
    pub time: String,
    #[serde(default)]
    pub level: String,
    #[serde(default)]
    pub text: String,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct EdgeGuardStatus {
    #[serde(default)]
    pub active: bool,
    #[serde(default)]
    pub suspended_pids: Vec<u32>,
    #[serde(default)]
    pub suspended_count: u32,
    #[serde(default)]
    pub edge_windows: u32,
    #[serde(default)]
    pub started_at: Option<String>,
    #[serde(default)]
    pub elapsed: u64,
    #[serde(default)]
    pub last_message: String,
    #[serde(default)]
    pub logs: Vec<GuardLog>,
    #[serde(default)]
    pub edge_exe: String,
    #[serde(default)]
    pub process_name: String,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct CodecOpenResult {
    #[serde(default)]
    pub kind: String,
    #[serde(default)]
    pub source: String,
    #[serde(default)]
    pub target: String,
    #[serde(default)]
    pub edit_path: String,
    #[serde(default)]
    pub text: String,
    #[serde(default)]
    pub count: u32,
    #[serde(default)]
    pub capacity: Option<i64>,
    #[serde(default)]
    pub version: Option<i64>,
    #[serde(default)]
    pub type_name: Option<String>,
    #[serde(default)]
    pub backup_edit: Option<String>,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct CodecEncodeResult {
    #[serde(default)]
    pub ok: bool,
    #[serde(default)]
    pub target: String,
    #[serde(default)]
    pub backup: Option<String>,
    #[serde(default)]
    pub edit_path: Option<String>,
    #[serde(default)]
    pub count: u32,
    #[serde(default)]
    pub capacity: Option<i64>,
    #[serde(default)]
    pub version: Option<i64>,
    #[serde(default)]
    pub byte_identical: bool,
    #[serde(default)]
    pub modified: bool,
    #[serde(default)]
    pub verification: String,
    #[serde(default)]
    pub message: String,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct VerifyStatus {
    #[serde(default)]
    pub q: i64,
    #[serde(default)]
    pub status: String,
    #[serde(default)]
    pub message: String,
    #[serde(default)]
    pub expected: String,
    #[serde(default)]
    pub actual: String,
    #[serde(default)]
    pub file: String,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct VerifyResult {
    #[serde(default)]
    pub ok: bool,
    #[serde(default)]
    pub approximate: bool,
    #[serde(default)]
    pub total: u32,
    #[serde(default)]
    pub verified: u32,
    #[serde(default)]
    pub statuses: Vec<VerifyStatus>,
    #[serde(default)]
    pub saved_count: u32,
    #[serde(default)]
    pub paper_dir: String,
    #[serde(default)]
    pub saved_error: String,
    #[serde(default)]
    pub message: String,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct RunMeta {
    #[serde(default)]
    pub run_id: String,
    #[serde(default)]
    pub status: String,
    #[serde(default)]
    pub mode: String,
    #[serde(default)]
    pub created_at: String,
    #[serde(default)]
    pub message: String,
    #[serde(default)]
    pub total: u32,
    #[serde(default)]
    pub has_report: bool,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct FlatTask {
    #[serde(default)]
    pub no: i64,
    #[serde(default)]
    pub text: String,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct SavedMysqlAnswer {
    #[serde(default)]
    pub markdown: String,
    #[serde(default)]
    pub steps: Vec<serde_json::Value>,
    #[serde(default)]
    pub model: String,
    #[serde(default)]
    pub latency_ms: Option<u64>,
    #[serde(default)]
    pub max_tokens: Option<u64>,
    #[serde(default)]
    pub generated_at: String,
    #[serde(default)]
    pub plan_ready: bool,
    #[serde(default)]
    pub truncated: bool,
    #[serde(default)]
    pub plan_error: String,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct FlatQuestion {
    #[serde(default)]
    pub id: String,
    #[serde(default)]
    pub kind: String,
    #[serde(default)]
    pub type_label: String,
    #[serde(default)]
    pub title: String,
    #[serde(default)]
    pub stem: String,
    #[serde(default)]
    pub intro: String,
    #[serde(default)]
    pub options: Vec<String>,
    #[serde(default)]
    pub answer: String,
    #[serde(default)]
    pub pick: String,
    #[serde(default)]
    pub explanation: String,
    #[serde(default)]
    pub mnemonic: String,
    #[serde(default)]
    pub sources: Vec<String>,
    #[serde(default)]
    pub tasks: Vec<FlatTask>,
    #[serde(default)]
    pub answer_folder: String,
    #[serde(default)]
    pub database: String,
    #[serde(default)]
    pub guide_available: bool,
    #[serde(default)]
    pub collected_at: Option<String>,
    #[serde(default)]
    pub mysql_answer: Option<SavedMysqlAnswer>,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct FlatQuestionsResponse {
    #[serde(default)]
    pub items: Vec<FlatQuestion>,
    #[serde(default)]
    pub stats: QuestionsStats,
    #[serde(default)]
    pub total: u32,
    #[serde(default)]
    pub page: u32,
    #[serde(default)]
    pub page_size: u32,
    #[serde(default)]
    pub pages: u32,
    #[serde(default)]
    pub filtered: u32,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct QuestionUpdateResponse {
    #[serde(default)]
    pub ok: bool,
    #[serde(default)]
    pub question: Option<FlatQuestion>,
    #[serde(default)]
    pub stats: QuestionsStats,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct QuestionsDeleteResponse {
    #[serde(default)]
    pub ok: bool,
    #[serde(default)]
    pub deleted: u32,
    #[serde(default)]
    pub stats: QuestionsStats,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct QuestionsStats {
    #[serde(default)]
    pub total: u32,
    #[serde(default)]
    pub choice: u32,
    #[serde(default)]
    pub mysql_practical: u32,
    #[serde(default)]
    pub mysql_answered: u32,
    #[serde(default)]
    pub explained: u32,
    #[serde(default)]
    pub unique_stems: u32,
    #[serde(default)]
    pub ai_learned: u32,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct WlksMysqlStatus {
    #[serde(default)]
    pub connected: bool,
    #[serde(default)]
    pub server_online: bool,
    #[serde(default)]
    pub databases: Vec<String>,
    #[serde(default)]
    pub host: String,
    #[serde(default)]
    pub port: Option<u32>,
    #[serde(default)]
    pub user: String,
    #[serde(default)]
    pub database: String,
    #[serde(default)]
    pub version: String,
    #[serde(default)]
    pub tables: Vec<String>,
    #[serde(default)]
    pub error: String,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct MysqlClientInfo {
    #[serde(default)]
    pub pid: u32,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub kind: String,
    #[serde(default)]
    pub label: String,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct WlksStatus {
    #[serde(default)]
    pub mysql_clients: Vec<MysqlClientInfo>,
    #[serde(default)]
    pub wlks_running: bool,
    #[serde(default)]
    pub ttlx_running: bool,
    #[serde(default)]
    pub pid: u32,
    #[serde(default)]
    pub mysql: WlksMysqlStatus,
    #[serde(default)]
    pub question_count: u32,
    #[serde(default)]
    pub last_question_id: Option<String>,
    #[serde(default)]
    pub last_question_title: Option<String>,
    #[serde(default)]
    pub last_question_has_guide: bool,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct WlksGuideStep {
    #[serde(default)]
    pub no: i64,
    #[serde(default)]
    pub title: String,
    #[serde(default)]
    pub kind: String,
    #[serde(default)]
    pub explain: String,
    #[serde(default)]
    pub sql: Vec<String>,
    #[serde(default)]
    pub sql_display: String,
    #[serde(default)]
    pub file: Option<String>,
    #[serde(default)]
    pub content: Option<String>,
}

#[derive(Deserialize, Clone, Default, Debug)]
pub struct WlksGuide {
    #[serde(default)]
    pub available: bool,
    #[serde(default)]
    pub question_id: String,
    #[serde(default)]
    pub title: String,
    #[serde(default)]
    pub database: String,
    #[serde(default)]
    pub answer_folder: String,
    #[serde(default)]
    pub note: String,
    #[serde(default)]
    pub message: String,
    #[serde(default)]
    pub steps: Vec<WlksGuideStep>,
}

#[derive(Deserialize, serde::Serialize, Clone, Default, Debug)]
pub struct WlksApplyStepResult {
    #[serde(default)]
    pub no: i64,
    #[serde(default)]
    pub title: String,
    #[serde(default)]
    pub ok: bool,
    #[serde(default)]
    pub detail: String,
    #[serde(default)]
    pub file: Option<String>,
    #[serde(default)]
    pub sql_count: u32,
}

#[derive(Deserialize, serde::Serialize, Clone, Default, Debug)]
pub struct WlksVerifyCheck {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub ok: bool,
    #[serde(default)]
    pub detail: String,
}

#[derive(Deserialize, serde::Serialize, Clone, Default, Debug)]
pub struct WlksVerification {
    #[serde(default)]
    pub ok: bool,
    #[serde(default)]
    pub checks: Vec<WlksVerifyCheck>,
    #[serde(default)]
    pub port: Option<u32>,
    #[serde(default)]
    pub message: String,
}

#[derive(Deserialize, serde::Serialize, Clone, Default, Debug)]
pub struct WlksApplyResult {
    #[serde(default)]
    pub ok: bool,
    #[serde(default)]
    pub results: Vec<WlksApplyStepResult>,
    #[serde(default)]
    pub failed_step: Option<i64>,
    #[serde(default)]
    pub message: String,
    #[serde(default)]
    pub verification: Option<WlksVerification>,
}
