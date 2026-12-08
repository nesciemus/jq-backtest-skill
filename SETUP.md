# 环境配置（首次使用，一次性）

> 本文档只在**第一次用 jq-backtest** 或**换新机器**时看一次。装完、配置完就不用再查。
> 聚宽网站的日常操作（注入代码 / 运行回测 / 抓数据）见 [SKILL.md](SKILL.md)，不在本文档。

## 安装本 skill

```bash
# clone 到 agent 的 skills 目录（Claude Code 默认 ~/.claude/skills/；本文档其余部分默认装在这个位置）
git clone https://github.com/nesciemus/jq-backtest-skill.git ~/.claude/skills/jq-backtest
```

---

## 安装清单

| # | 要装的 | 是什么 | 为什么需要 | 备注 |
|---|---|---|---|---|
| 1 | **uv** | Python 包管理器 | 装 browser-act-cli | 官方安装法见下 |
| 2 | **browser-act-cli** | 浏览器自动化 CLI（底层 playwright） | 本 skill 驱动聚宽网站 | **锁 `0.1.27`**（见末「锁版本说明」）|
| 3 | **chromium**（playwright 内核） | playwright 驱动的浏览器内核 | chrome 类型需要 | `playwright install` 自动选版（0.1.27 配 chromium-1223）|
| 4 | **ffmpeg** | 截图 / 录屏依赖 | browser-act 截图功能 | 各系统自行装，见下 |
| 5 | **Google Chrome**（浏览器） | 本地浏览器 | chrome 类型实际驱动本地 Chrome.app | 各系统自行装，见下 |

---

## 通用安装命令（跨平台一致）

### 1. uv（官方安装法，不假设包管理器）

```bash
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh
# Windows (PowerShell)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

### 2. browser-act-cli（锁 0.1.27）

```bash
uv tool install browser-act-cli==0.1.27 --python 3.12
```

### 3. chromium（⚠️ 必须单独装，漏装会弹不出窗）

`uv tool install` 只装 python 包，**不下载浏览器二进制**——这步漏装就是踩坑 #23 的根因：chrome 类型 `--headed` 命令成功但弹不出窗 → 无法登录聚宽。

browser-act 装在 uv tool 的隔离 venv，chromium 必须装进**那个 venv**：

```bash
# 先定位 uv tool 根目录（uv 默认 ~/.local/share/uv/tools）：
uv tool dir
# 用该目录下 browser-act-cli 的 python 跑 playwright install：
#   macOS / Linux:   <uv tool dir>/browser-act-cli/bin/python -m playwright install chromium
#   Windows:         <uv tool dir>\browser-act-cli\Scripts\python.exe -m playwright install chromium
```

---

## 不通用的（只列需要装，按你系统自己装，不写具体法）

- **ffmpeg**：需要装。各系统包管理器不同，自行安装。
- **Google Chrome**：需要装（chrome 类型驱动本地 Chrome.app）。官方下载安装。

---

## 配置聚宽登录（软件装完后）

```bash
# 1. 创建 chrome 类型浏览器（首次会弹 Confirmation Gate，授权即可）
browser-act browser create --name jq-backtest --type chrome --desc "聚宽网站自动化回测"
#    返回 browser id，填到下面 <BROWSER_ID>

# 2. --headed 弹窗，在弹出的 Chrome 窗口里手动登录聚宽
browser-act --session jq browser open <BROWSER_ID> "https://www.joinquant.com/user/login/index" --headed
```

⚠️ **登录后别关窗口**（关=进程退出=cookie 丢=下次还得重登），要看不见就**最小化**（Cmd+M / Win+D）。聚宽 cookie 是 session-only，详见 [SKILL.md](SKILL.md)「browser 类型铁律」。

> **用 WorkBuddy 等沙箱 agent（macOS）？** 它自己拉不起 Chrome（Seatbelt 沙箱会让 Chrome 子进程崩溃）。先运行一次 `examples/make_launcher_app.command` 生成 `启动聚宽回测浏览器.app`（双击一次即可）；之后每次让 agent 执行 `open "<skill目录>/examples/启动聚宽回测浏览器.app"`（或用户双击它）在沙箱外拉起浏览器并登录聚宽，再让 agent 跑回测——agent 只 attach 复用，全程不再启动浏览器。详见 [TROUBLESHOOTING.md](TROUBLESHOOTING.md) #11。**Windows 上的 WorkBuddy 实测通过**（未出现此问题）；Windows 不使用 `.app` 启动器。

---

## 验证全部装对（端到端）

```bash
# 1. 版本检查
uv --version
browser-act --version          # 应为 0.1.27
ffmpeg -version

# 2. 浏览器能弹 + JS 能跑
browser-act browser create --name setup-test --type chrome
browser-act --session jq browser open <id> "https://example.com" --headed   # 应弹出 Chrome 窗
browser-act --session jq eval "document.title"                               # 应返回页面标题

# 3. 跑通一次最简回测（端到端验证 skill 全链路）
python3 ~/.claude/skills/jq-backtest/jq_verify.py \
  --strategy ~/.claude/skills/jq-backtest/examples/dual_ma_etf.py \
  --start 2024-01-01 --end 2024-06-30 \
  --browser-id jq-backtest --name setup_test
#    确认产出 jq_exports/<backtestid>_setup_test/ 下 7 件套
#    （metrics.json / result_daily.csv / transactions.csv / positions.csv / log.txt / strategy.py）
```

**已验证组合（截至 2026-12-08，`workbuddy` 分支，用户自测）**：Claude Code · macOS ✅；WorkBuddy · macOS ✅；WorkBuddy · Windows ✅（端到端，含 7 件套导出）。其他 agent / Linux 未实测。

---

## 锁版本 0.1.27 说明

本 skill 的全部经验（CLI 用法、踩坑诊断、session 行为）基于 **0.1.27**。PyPI 最新是 **1.3.1**（跨了 0.1.x → 1.0.0 major 分水岭 + 十几个版本）。

- **接口层查证无破坏**：`eval` / `browser open` / `state` / `click` / `get-skills core --skill-version 2.0.2` 在 1.3.1 文档里全部保留、语法兼容。
- **行为层未实测**：session 句柄、`--headed` 复用、chromium 版本要求是否变——没在新机器验证过。
- 所以**默认锁 0.1.27** 对齐现有经验。想升 1.3.1：先在新机器装 1.3.1 照本文档跑一遍验证，确认无坑再迁本机和 skill。
