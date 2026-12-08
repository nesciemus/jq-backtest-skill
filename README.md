# jq-backtest

一个 Agent Skill（开放格式，在 [Claude Code](https://claude.com/claude-code) 上完成端到端验证）：让 AI agent 能编写[聚宽（JoinQuant）](https://www.joinquant.com)量化策略，并通过浏览器自动化在聚宽网站上执行完整回测、把全部结果数据提取到本地。

## 它做什么

- **策略编写参考**（SKILL.md Part 1）：聚宽策略框架、下单/持仓/行情 API 速查、常见坑（持仓查询报错、100 股整数倍、指数数据要用 `get_price` 等），配套官方 API 文档离线副本。
- **回测自动化**（SKILL.md Part 2 + `jq_verify.py`）：一条命令完成
  **额度闸 → 新建/复用策略 → 注入代码（base64 双写防跑错策略）→ 设回测日期 → 命名 → 提交运行 → 轮询完成 → 下载 7 件套产物**。

### 回测产物（7 件套）

```
jq_exports/<32位backtestId>_<描述>/
├── metrics.json      # 21 个汇总指标（DOM 原始值）
├── result_daily.csv  # 每日收益（GBK→UTF-8）
├── transactions.csv  # 交易记录
├── positions.csv     # 每日持仓
├── log.txt           # 完整回测日志（zip→UTF-8）
├── strategy.py       # 策略源码副本
└── runtime_min.json  # 耗时记账
```

`jq_verify.py` 内置额度记账（`jq_credit.json`，日切重置），按聚宽 VIP 180 CPU 分钟/天的上限留余量，防止 agent 连跑把当日额度烧穿。

## 快速开始

环境安装、浏览器配置、端到端验证全程**交给 agent 照 [SETUP.md](SETUP.md) 做**——README 不重复这些命令，SETUP 是一次性文档，装完不用再看。

**Claude Code 用户**（clone 后自动识别、按需触发）：

```bash
git clone https://github.com/nesciemus/jq-backtest-skill.git ~/.claude/skills/jq-backtest
```

然后对 Claude Code 说一句：

> 按 SETUP.md 装好 jq-backtest 环境，并用 examples/dual_ma_etf.py 跑通端到端验证。

装不上时把 [TROUBLESHOOTING.md](TROUBLESHOOTING.md) 一并丢给它。

**其他 agent / 手动安装**：把 SETUP.md、SKILL.md 作为操作手册载入即可（详见「在其他 agent 上使用」），依赖清单与逐条命令都在 SETUP.md。

## 一条命令跑回测

```bash
python3 ~/.claude/skills/jq-backtest/jq_verify.py \
  --strategy examples/dual_ma_etf.py \
  --start 2024-01-01 --end 2024-06-30 \
  --browser-id jq-backtest --name dual_ma_etf
```

常用参数：

| 参数 | 作用 |
|---|---|
| `--strategy <file>.py` | 聚宽策略脚本路径 |
| `--start` / `--end` | 回测起止日期 YYYY-MM-DD |
| `--browser-id <id 或 name>` | browser-act 浏览器 ID 或 name |
| `--name <名>` | 聚宽策略名（默认=脚本名去 `.py`） |
| `--reuse <algorithmId>` | 复用已有策略就地改代码重跑（调试 bug 不新建） |

## 文档导航

| 文件 | 内容 |
|---|---|
| [SKILL.md](SKILL.md) | 主文档：策略编写 API 速查（Part 1）+ 回测自动化工作流与 25 条踩坑清单（Part 2） |
| [SETUP.md](SETUP.md) | 首次安装清单 + 端到端验证（一次性） |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md) | 常见故障排查 |
| `references/manual_backtest_flow.md` | browser-act 分步手动流程（脚本跑不通时的兜底） |
| `references/api_reference.md` `references/jqdata/` | 聚宽官方文档离线副本（来源见 [references/SOURCE.md](references/SOURCE.md)） |
| `test_click_run.py` | 只读诊断脚本：click_run 到底点了"编译运行"还是"完整回测" |

## 工作原理

聚宽没有开放的回测 API，本 skill 通过 [browser-act](https://pypi.org/project/browser-act-cli/)（playwright CDP）驱动本地 Chrome 操作聚宽网页：

1. **代码注入**：`window.editor.setValue` + React setter 双写表单 `#code` textarea（只写编辑器不同步表单会静默跑错策略——踩坑 #25，最阴险的一条）。
2. **提交回测**：走页面自己的 `window.newHuice()` 入口（内部设 `type=0` = 完整回测；直接调 `handleBuildBacktest` 只会触发"编译运行"——踩坑 #22）。
3. **数据提取**：4 个导出按钮全走 `window.location.href` 自动化接不住，改用 `fetch` + base64 回传宿主机解码（CSV GBK、JSON `limit=50000`、日志异步打包 zip）。

### 浏览器实例

本 skill 用 browser-act 的 `chrome` 类型驱动一个**独立的 Chrome 实例**（独立 profile），不是接管你的日常浏览器——这是这种驱动方式的默认形态。

- **好的一面**：独立 profile 不共享日常浏览器的 cookie/tab；聚宽登录态是 session-only（只在该实例进程里，不落盘）；skill 禁止 `--source-profile` / cookie import，日常登录态不会被带进自动化环境；自动化只在自己实例里开窗操作，不占用你正在用的窗口和标签；实例出问题可以单独重启。
- **代价**：需要在实例里单独登录聚宽；浏览器要常开（最小化即可），关掉登录态就丢；多一个 Chrome 进程的内存占用。建议实例里只登聚宽，别顺手登其它账号。

聚宽前端接口可能随时变更导致 skill 失效，无兼容性保证（_selector/端点速查都写在 SKILL.md，改版时按文档定位新位置即可修）。

## 在其他 agent 上使用

SKILL.md 采用开放的 Agent Skills 格式，并非 Claude 专用：

- **Claude Code / Claude.ai / Claude Desktop**：放入 skills 目录后自动触发（本项目在此环境完成端到端验证）。
- **其他支持 Agent Skills 的 agent**：按各自规范加载本目录即可。
- **运行在沙箱里的桌面 agent（macOS，如 WorkBuddy）**：它自己启动不了 Chrome（macOS Seatbelt 沙箱会让 Chrome 子进程崩溃）。先运行一次 `examples/make_launcher_app.command` 生成 `启动聚宽回测浏览器.app`；之后每次让 agent 执行 `open "<skill目录>/examples/启动聚宽回测浏览器.app"`（或用户双击它）在沙箱外拉起浏览器并登录聚宽，再让 agent 跑回测——agent 只 attach 复用这个已登录的浏览器。详见 [TROUBLESHOOTING.md](TROUBLESHOOTING.md) #11。
- **Windows 上的 WorkBuddy**：同一 `workbuddy` 分支端到端实测通过（含 7 件套导出）；browser-act 可直接启动 Chrome；`.app` 启动器仅适用于 macOS。
- **不支持 skill 机制的 agent**：把 `SKILL.md`（或 `references/manual_backtest_flow.md`）直接作为操作手册载入，然后照文档执行命令。
- 核心脚本 `jq_verify.py` 是纯 CLI（依赖 browser-act + Python），不依赖任何 Claude API，agent 或人手动跑都可以。

## 验证状态

| 组合 | 状态 | 备注 |
|---|---|---|
| Claude Code · macOS | ✅ 实测通过 | 主开发环境 |
| WorkBuddy · macOS | ✅ 实测通过 | 沙箱环境，启动方式见 [TROUBLESHOOTING.md](TROUBLESHOOTING.md) #11 |
| WorkBuddy · Windows | ✅ 实测通过 | 端到端（含 7 件套导出），browser-act 直接启动 Chrome |
| 其他 agent · Linux | ⏳ 未实测 | 欢迎反馈 |

端到端口径：写策略文件 → `jq_verify.py` 提交完整回测 → 轮询完成 → 导出 7 件套（metrics / result_daily / transactions / positions / log / strategy / runtime）。

## 免责声明

- 本项目通过浏览器自动化操作**用户自己**的聚宽账户，**不收集、不传输任何账号信息**。
- 与聚宽官方无关。使用即视为遵守[聚宽用户协议](https://www.joinquant.com/terms)；请控制回测频率，勿对聚宽服务造成压力。
- `references/` 下的官方文档副本仅作离线查阅便利，版权归聚宽所有，最新内容以[官方文档](https://www.joinquant.com/help/api/help)为准。
- 本项目仅供学习研究，不构成任何投资建议。

## License

[MIT](LICENSE)
