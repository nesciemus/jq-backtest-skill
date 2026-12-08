# 故障排查

本文档记录 jq-backtest skill 使用过程中可能遇到的问题和解决方案。

## 前置依赖检查

如果你的环境**不是从零开始**，可以跳过大部分内容。以下仅列出可能缺失的依赖：

```bash
# 快速检查
uv --version          # uv 包管理器
browser-act --version # browser-act CLI
ffmpeg -version       # 录屏/截图依赖
which chrome || which google-chrome || which chromium  # 浏览器
```

## 常见问题

### 1. `browser-act: command not found`

**原因**：browser-act CLI 未安装或不在 PATH 中。

**解决**：
```bash
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh
uv tool install browser-act-cli --python 3.12

# Windows (PowerShell)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
uv tool install browser-act-cli --python 3.12
```

### 2. `ffmpeg not found`

**原因**：browser-act 的截图/录屏功能依赖 ffmpeg。

**解决**：
```bash
# macOS
brew install ffmpeg

# Linux (Debian/Ubuntu)
sudo apt install ffmpeg

# Windows
scoop install ffmpeg
# 或
winget install ffmpeg
```

### 3. `No Chrome/Chromium found`

**原因**：browser-act 需要系统已安装 Chrome 或 Chromium，不自带浏览器。

**解决**：安装 Chrome 或 Chromium，确保在默认路径或 PATH 中。

### 4. 浏览器创建时弹出权限确认（Confirmation Gate）

**说明**：这是 browser-act 的安全机制，**不是错误**。

**操作**：阅读提示内容，确认后授权即可。首次创建浏览器需要用户同意。

### 5. `browser-act auth login` 相关问题

**说明**：browser-act 的 `auth` 命令用于云端代理服务（可选），本地浏览器自动化**不需要登录**。

如果你只用本地 Chrome 做自动化，可以忽略所有 `auth` 相关命令。

### 6. Linux 下浏览器启动失败 / 崩溃

**可能原因**：缺少 Chromium 运行所需的系统库。

**解决**：
```bash
# Debian/Ubuntu
sudo apt install libglib2.0-0 libnss3 libatk1.0-0 libatk-bridge2.0-0 \
                 libcups2 libdrm2 libxkbcommon0 libxcomposite1 \
                 libxdamage1 libxfixes3 libxrandr2 libgbm1 libasound2

# 其他发行版请参考 Chromium 官方依赖列表
```

### 7. Windows 防火墙阻止连接

**原因**：browser-act 通过 CDP (Chrome DevTools Protocol) 与浏览器通信，可能被防火墙拦截。

**解决**：允许 Python / browser-act 通过防火墙，或在防火墙规则中放行本地 CDP 端口（通常在 9222 附近）。

### 8. 聚宽网站登录态失效

**原因**：聚宽登录 cookie（`token` / `PHPSESSID`）是 **session-only**——只在 chrome 实例进程内存里，**过夜 / 换网络 / 关 chrome 窗口（=进程退出）** 必丢。**不是** profile 快照，也**不支持导入**（reimport / cookie import 会被聚宽判异常强制重登）。

**解决**：在 chrome 实例 `--headed` 窗口里**直接重新登录**聚宽（正路就是实例内登）。⚠️ **登录后别关窗口**（关=进程退出=cookie 丢=下次还得重登），要看不见就**最小化(Cmd+M)**（进程还在跑=登录态保住）。详见 SKILL.md「browser 类型铁律」。

### 9. 回测数据导出失败 / 文件不完整

**原因**：聚宽前端 API 变更或网络问题。

**解决**：
1. 检查 SKILL.md 中「踩坑清单」第 4-7 条
2. 确认 fetch 请求带 `credentials: 'include'`
3. 检查返回的 JSON 中 `data.max` 字段（`false` = 数据被截断，需加大 `limit` 参数）

### 10. tmux / 远程终端里 `--headed` 弹不出窗

**说明**：tmux 环境下 headed 模式有时弹不出浏览器窗口（GUI 会话传递问题），命令本身仍返回成功。

**解决**：多重试几次，或退出 tmux 直接在终端跑。

### 11. 沙箱化 agent（如 WorkBuddy）拉起 Chrome 即崩溃 / 浏览器永远不出现

> 仅 macOS（Seatbelt 沙箱）。**Windows 上的 WorkBuddy 实测通过**（未出现此问题）；启动器仅适用于 macOS。Windows 上若 `--headed` 窗口没弹出，属于 headless 会话复用（SKILL.md 踩坑 #24）——关闭该 session 后用 `--headed` 重开即可，与本条无关。

**症状**：
- agent 内执行回测时，Chrome 启动几秒后崩溃（崩溃报告 `EXC_BREAKPOINT (SIGTRAP)`，系统日志出现 `sandbox initialization failed` / `forbidden-sandbox-reinit`）
- 或 `browser open` 命令返回成功，但窗口永远不出现

**原因**：WorkBuddy 等 Electron agent 运行在 macOS Seatbelt 沙箱里，它 spawn 的 Chrome 子进程继承了受限沙箱，Chrome 起不来。这不是 browser-act 版本问题（0.1.27 / 0.1.30 表现相同），同一个实例、同一个 profile 从普通终端启动完全正常。

**解决**：浏览器由用户在沙箱外先拉起，agent 只 attach：
1. 在沙箱外启动浏览器：推荐 `open "<本 skill 安装目录>/examples/启动聚宽回测浏览器.app"`（沙箱里的 agent 也能直接执行；.app 由 launchd 拉起，不弹终端）。还没有 .app 时，让用户双击一次 `examples/make_launcher_app.command` 生成（或直接双击 `examples/start_browser.command`）。⚠️ 不要让 agent 直接 `bash` 执行这两个脚本（子进程仍继承沙箱，照样崩）；也不要直接 `open` 那个 .command——Terminal 已在运行时，系统转发要发 AppleEvent，沙箱进程会被拒（静默失败）。它用 browser-act 以 `--headed` 打开聚宽登录页
2. 在弹出的 Chrome 里登录聚宽，然后**最小化**（不要关闭）
3. 回到 WorkBuddy，让 agent 跑 `jq_verify.py`——它通过 browser-act 会话直接复用这个已登录的浏览器，不再自己启动
4. Chrome 被关掉后重复第 1 步（登录态 session-only，关窗口即失效）

## 获取帮助

- browser-act 官方文档：运行 `browser-act get-skills core --skill-version 2.0.2`
- 本 skill 问题：在 GitHub 仓库提交 issue
