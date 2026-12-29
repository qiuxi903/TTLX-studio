//! Spawns the Python agent as a sidecar and speaks JSON Lines with it.

use serde_json::{json, Value};
use std::env;
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::mpsc::{self, Receiver};
use std::thread;

#[cfg(windows)]
use std::os::windows::process::CommandExt;

pub enum BridgeMsg {
    Json(Value),
    Eof(String),
}

pub struct AgentProcess {
    child: Child,
    stdin: ChildStdin,
    next_id: u64,
}

impl AgentProcess {
    pub fn send(&mut self, cmd: &str, params: Value) -> Result<u64, String> {
        self.next_id += 1;
        let id = self.next_id;
        let req = json!({"id": id, "cmd": cmd, "params": params});
        let line = serde_json::to_string(&req).map_err(|e| e.to_string())?;
        writeln!(self.stdin, "{}", line).map_err(|e| format!("写入 Python Agent 失败: {e}"))?;
        self.stdin.flush().map_err(|e| format!("刷新 Python Agent 管道失败: {e}"))?;
        Ok(id)
    }
}

impl Drop for AgentProcess {
    fn drop(&mut self) {
        let _ = self.send("shutdown", json!({}));
        // Give the Python agent time to resume any suspended practice process and exit cleanly.
        let deadline = std::time::Instant::now() + std::time::Duration::from_millis(1800);
        loop {
            match self.child.try_wait() {
                Ok(Some(_)) => return,
                _ => {}
            }
            if std::time::Instant::now() >= deadline {
                break;
            }
            thread::sleep(std::time::Duration::from_millis(25));
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

/// Find the folder that contains the ``ttlx_agent`` Python package.
pub fn find_project_root() -> PathBuf {
    let mut candidates: Vec<PathBuf> = Vec::new();
    if let Ok(p) = env::var("TTLX_HOME") {
        candidates.push(PathBuf::from(p));
    }
    if let Ok(exe) = env::current_exe() {
        let mut cur = exe.parent().map(|p| p.to_path_buf());
        for _ in 0..4 {
            if let Some(d) = cur {
                candidates.push(d.clone());
                cur = d.parent().map(|p| p.to_path_buf());
            } else {
                break;
            }
        }
    }
    if let Ok(cwd) = env::current_dir() {
        candidates.push(cwd);
    }
    // Development fallback: <project>/rust-ui/target/... -> <project>
    candidates.push(PathBuf::from(env!("CARGO_MANIFEST_DIR")).join(".."));
    for c in &candidates {
        if c.join("ttlx_agent").join("__init__.py").is_file() {
            if let Ok(canon) = c.canonicalize() {
                let text = canon.to_string_lossy();
                if let Some(stripped) = text.strip_prefix(r"\\?\") {
                    return PathBuf::from(stripped);
                }
                return canon;
            }
            return c.clone();
        }
    }
    candidates.into_iter().next().unwrap_or_else(|| PathBuf::from("."))
}

fn python_candidates(root: &Path) -> Vec<(String, Vec<String>)> {
    let mut out: Vec<(String, Vec<String>)> = Vec::new();
    if let Ok(p) = env::var("TTLX_PYTHON") {
        if !p.trim().is_empty() {
            out.push((p, vec![]));
        }
    }
    for rel in ["venv/Scripts/python.exe", ".venv/Scripts/python.exe", "python/python.exe"] {
        let p = root.join(rel);
        if p.is_file() {
            out.push((p.to_string_lossy().to_string(), vec![]));
        }
    }
    out.push(("python".to_string(), vec![]));
    if let Ok(local) = env::var("LOCALAPPDATA") {
        for ver in ["Python312", "Python311", "Python313", "Python310"] {
            let p = PathBuf::from(&local).join("Programs").join("Python").join(ver).join("python.exe");
            if p.is_file() {
                out.push((p.to_string_lossy().to_string(), vec![]));
            }
        }
    }
    out.push(("py".to_string(), vec!["-3".to_string()]));
    out
}

pub fn spawn_agent(root: &Path) -> Result<(AgentProcess, Receiver<BridgeMsg>), String> {
    let mut last_err = String::new();
    for (program, prefix) in python_candidates(root) {
        let mut cmd = Command::new(&program);
        cmd.args(&prefix);
        cmd.args(["-u", "-m", "ttlx_agent", "bridge"]);
        cmd.current_dir(root);
        cmd.env("TTLX_HOME", root);
        cmd.env("PYTHONUTF8", "1");
        cmd.env("PYTHONIOENCODING", "utf-8");
        cmd.env("PYTHONUNBUFFERED", "1");
        let old_path = env::var("PYTHONPATH").unwrap_or_default();
        let new_path = if old_path.is_empty() {
            root.to_string_lossy().to_string()
        } else {
            format!("{};{}", root.to_string_lossy(), old_path)
        };
        cmd.env("PYTHONPATH", new_path);
        cmd.stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null());
        #[cfg(windows)]
        {
            cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
        }
        match cmd.spawn() {
            Ok(mut child) => {
                let stdin = child.stdin.take().ok_or_else(|| "无法打开 Agent stdin".to_string())?;
                let stdout = child.stdout.take().ok_or_else(|| "无法打开 Agent stdout".to_string())?;
                let (tx, rx) = mpsc::channel::<BridgeMsg>();
                thread::spawn(move || {
                    let reader = BufReader::new(stdout);
                    for line in reader.lines() {
                        match line {
                            Ok(l) => {
                                let t = l.trim();
                                if t.is_empty() {
                                    continue;
                                }
                                match serde_json::from_str::<Value>(t) {
                                    Ok(v) => {
                                        if tx.send(BridgeMsg::Json(v)).is_err() {
                                            break;
                                        }
                                    }
                                    Err(e) => {
                                        let _ = tx.send(BridgeMsg::Json(json!({
                                            "type": "event", "event": "bridge_log",
                                            "data": {"message": format!("无法解析 Agent 输出: {e}")}
                                        })));
                                    }
                                }
                            }
                            Err(e) => {
                                let _ = tx.send(BridgeMsg::Eof(format!("读取 Agent 输出失败: {e}")));
                                return;
                            }
                        }
                    }
                    let _ = tx.send(BridgeMsg::Eof("Python Agent 已退出".to_string()));
                });
                return Ok((AgentProcess { child, stdin, next_id: 0 }, rx));
            }
            Err(e) => {
                last_err = format!("{program}: {e}");
            }
        }
    }
    Err(format!(
        "无法启动 Python Agent（{last_err}）。请确认完整解压了便携包：应包含 python\\python.exe、ttlx_agent\\ 和 bin\\ttlx-studio.exe；若直接运行源码，请安装 Python 3.10+。"
    ))
}
