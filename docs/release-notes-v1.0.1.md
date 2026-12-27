# TTLX Studio v1.0.1

修复两个影响日常练习的误触发问题。

> 仅用于练习 / 模拟模式与错题复盘，请勿用于真实计分考试。

## 修复内容

### 1. 不使用 MySQL 时不再弹 WLKS 错误

- 进入「MySQL 实操」页面现在只刷新 K_CLIENT / MySQL 状态，**不再自动读取 MySQL 题目**。
- 没有打开 `C:\WLKS\K_CLIENT.EXE` 时，不会弹出「操作失败：未检测到…」或「WLKS 读取失败：…」。
- 只有手动点击「读取当前题目」时才会尝试读取；K_CLIENT 未启动时只在 MySQL 页面内显示提示，不弹 Toast，也不写入错误日志。

### 2. 交卷后的错题本 / 解析页不再被当成考试页

- 客户端在交卷后显示「错题本」「错题训练」「试题解析」「答案和解析」等只读页面时，扫描会在点击前中止。
- 这些页面的文本不会再进入 AI 解题，也不会被点击选项、按 F2 翻页或写入 `data/questions.json`。
- 被拦截的运行会记录为 `error`，并写明原因；不会生成 `answers.json` 或 AI 新题记录。
- 正常答题页的扫描 / 作答逻辑不变。

## 升级

1. 关闭正在运行的 TTLX Studio。
2. 用新发行包替换程序文件（保留自己的 `data\` 与 `runs\`）。
3. 运行 `bin\ttlx-studio.exe`。版本显示为 `1.0.1`。

## 验证

- 新增回归测试覆盖：错题本页面（标签 + 编号树 + A–D 文本）、答案和解析窗口标题、以及查看页被拦截后不调用 AI、不写入题库。
- 相关自动化与 Agent 测试：**17 passed**。
- 全量测试（Windows / Python 3.12）：**64 passed, 1 skipped**；另有 1 项既有进程挂起测试在当前机器失败（`test_real_native_suspend_and_resume_on_dummy_process`，NtSuspendProcess 返回成功但子进程未冻结，与本次修改无关）。
- 使用完整测试数据（527 题 / 137 条 AI 缓存 / 10 次历史运行）启动验证通过；测试实例已同步到 v1.0.1。

## 下载

- Windows x64 便携包：`TTLX-Studio-v1.0.1-windows-x64.zip`
- 校验：`SHA256SUMS.txt`
