---
name: jq-backtest
description: 聚宽量化策略编写与回测自动化 - 编写聚宽策略代码，通过browser-act自动执行回测并提取数据到本地。当用户要求编写聚宽策略、运行聚宽回测、在聚宽上测试策略、导出回测数据时使用此skill。
version: "2.4.0"
author: "韭菜饺子1122"
license: "MIT"
homepage: "https://www.joinquant.com/help/api/help#name:api"
---

# 聚宽量化策略编写与回测自动化

> **⚠️ 免责声明**：本 skill 通过浏览器自动化操作用户**自己**的聚宽账户（无任何账号信息收集/传输），与聚宽官方无关，使用即视为遵守聚宽用户协议。聚宽前端接口可能随时变更导致本 skill 失效，无任何兼容性保证。
>
> **🛑 本 skill 是参考文档，不是操作指令。加载后不要自动执行任何命令。仅当用户明确提出"帮我回测"/"在聚宽上运行策略"等请求时，才按照 Part 2 的工作流逐步操作。**

本 skill 覆盖两个场景：
1. **编写聚宽策略代码**（策略框架、API 参考、常见问题）— 用户问到聚宽 API 时查阅
2. **自动化回测并提取数据**（通过 browser-act 浏览器自动化）— 用户明确要求回测时才执行

> **⚠️ 当用户要求执行回测（Part 2）时，必须先通过 Skill tool 调用 `browser-act:browser-act` skill，加载 browser-act 使用指南（`get-skills core`），然后再按本 skill 的工作流操作。不要跳过这一步。**

---

# Part 1: 策略编写 API 参考

## 导入方式

```python
from jqdata import *  # 推荐方式，可直接使用所有API
```

## 策略框架

```python
from jqdata import *

def initialize(context):
    g.security = '000001.XSHE'           # 交易标的
    set_benchmark('000300.XSHG')         # 基准
    set_option('use_real_price', True)   # 动态复权（必须开启）
    run_daily(trade_logic, time='14:50') # 定时运行

def trade_logic(context):
    # 交易逻辑
    pass
```

**可选函数**：`before_trading_start`(开盘前9:00)、`after_trading_end`(收盘后15:30)、`handle_data`(每bar运行)

## 定时运行

```python
run_daily(func, time='14:50')           # 每天
run_weekly(func, weekday=1, time='9:30') # 每周一
run_monthly(func, monthday=1, time='9:30') # 每月第一天
run_daily(func, time='every_bar')       # 每分钟（分钟频率）
```

## 下单函数

```python
order('000001.XSHE', 100)                    # 按股数
order_value('000001.XSHE', 10000)            # 按金额
order_target('000001.XSHE', 0)               # 调整到目标股数（0=清仓）
order_target_value('000001.XSHE', 10000)     # 调整到目标金额

# 融资融券
marginsec_open('000001.XSHE', 1000)          # 融资买入
marginsec_close('000001.XSHE', 1000)         # 卖券还款
```

## 持仓与资金

```python
# 正确的持仓查询方式
if '000001.XSHE' in context.portfolio.positions:
    pos = context.portfolio.positions['000001.XSHE']
    amount = pos.total_amount       # 总持仓
    closeable = pos.closeable_amount # 可卖持仓

# 融资融券账户
long_pos = context.portfolio.long_positions.get('159915.XSHE')
short_pos = context.portfolio.short_positions.get('159915.XSHE')

# 资金
context.portfolio.total_value      # 总资产
context.portfolio.available_cash   # 可用资金
```

## 行情数据

```python
# 历史数据（推荐，用于股票/ETF）
hist = attribute_history('000001.XSHE', 20, '1d', ['close'])
close = hist['close']
ma20 = close.mean()

# 指数数据（必须用 get_price，attribute_history 不支持指数）
df = get_price('000300.XSHG', end_date=context.previous_date, frequency='daily',
               fields=['close'], count=20)
close = df['close']

# 当日数据
curr = get_current_data('000001.XSHE')
curr.open_price    # 开盘价
curr.high_limit    # 涨停价
curr.low_limit     # 跌停价
curr.paused        # 是否停牌

# 多标的数据
bars = get_bars(['000001.XSHE', '600000.XSHG'], count=20, unit='1d', fields=['close'])
```

## 常用指数代码

```python
'000001.XSHG'   # 上证指数
'000300.XSHG'   # 沪深300
'000852.XSHG'   # 中证1000
'399006.XSHE'   # 创业板指
'399001.XSHE'   # 深证成指
```

## 账户设置

```python
# 融资融券账户
set_subportfolios([SubPortfolioConfig(cash=context.portfolio.starting_cash, type='stock_margin')])

# 手续费设置
set_order_cost(OrderCost(open_tax=0, close_tax=0.001, open_commission=0.0003,
                         close_commission=0.0003, min_commission=5), type='stock')
```

## 常见问题

### 1. 持仓查询报错

```python
# 错误：position = context.portfolio.positions['000001.XSHE'].total_amount
# 正确：
if '000001.XSHE' in context.portfolio.positions:
    position = context.portfolio.positions['000001.XSHE'].total_amount
else:
    position = 0
```

### 2. 订单数量必须是100的整数倍

```python
amount = int(target_value / price / 100) * 100
```

### 3. 检查是否可融券

```python
margin_stocks = get_marginsec_stocks(context.current_dt.date())
can_short = '159915.XSHE' in margin_stocks
```

## 完整示例：双均线ETF策略

```python
from jqdata import *

def initialize(context):
    g.security = '000001.XSHE'
    set_benchmark('000300.XSHG')
    set_option('use_real_price', True)
    run_daily(trade_logic, time='14:50')

def trade_logic(context):
    hist = attribute_history(g.security, 20, '1d', ['close'])
    ma = hist['close'].mean()
    price = hist['close'][-1]

    holding = context.portfolio.positions.get(g.security)
    amount = holding.total_amount if holding else 0

    if price > ma and amount == 0:
        order_value(g.security, context.portfolio.available_cash)
    elif price < ma and amount > 0:
        order_target(g.security, 0)

    record(price=price, ma=ma)
```

## 参考文档

- **API 参考**：`references/api_reference.md`（完整 API 文档）
- **数据文档**：`references/jqdata/` 目录下的专题文档：
  - `股票数据.md` `场内基金数据.md` `场外基金数据.md` `指数数据.md` `期货数据.md` `期权数据.md` `债券数据.md`
  - `宏观经济数据.md` `行业概念数据.md` `舆情数据.md` `聚宽因子库.md` `技术分析指标.md`
  - `Alphas101.md` `Alphas191.md` `关于聚宽数据.md`

---

# Part 2: 回测自动化

通过 browser-act 浏览器自动化，在聚宽网站上执行策略回测并提取数据到本地。

## 优先用 jq_verify.py 一键脚本（本 skill 自带）

> 路径 `<本 skill 安装目录>/jq_verify.py`（默认安装位置 `~/.claude/skills/jq-backtest/jq_verify.py`，见 [SETUP.md](SETUP.md)）。把下面 Step 1-7 的 browser-act 手动流程封装成一条命令：credit-闸 开策略 改日期 命名 点运行 抓 backtestId 轮询收益 下载 7 件套产物。优先用它省 token；只有脚本跑不通/需手动诊断时才回退到下面分步 browser-act。

| 参数 | 作用 |
|---|---|
| --strategy <file>.py | 聚宽策略脚本路径 |
| --start / --end | 回测起止日期 YYYY-MM-DD |
| --browser-id <id 或 name> | browser-act 浏览器 ID 或 name（认 name, bug-057） |
| --name <名> | 聚宽策略名（默认=脚本名去 .py，内化命名规范，杜绝默认名） |
| --reuse <algorithmId> | 复用已有策略 edit 页就地改代码（内化踩坑#14：调试同一策略 bug 不新建）；与 --no-auto-new 互斥 |
| --desc <后缀> | 输出目录后缀 |
| --skip-credit / --no-auto-new | 调试用 |

```bash
python3 ~/.claude/skills/jq-backtest/jq_verify.py \
  --strategy examples/dual_ma_etf.py \
  --start 2020-01-01 --end 2026-06-30 \
  --browser-id jq-backtest --name dual_ma_etf
# 调试同一策略 bug（不新建, 踩坑#14）：加 --reuse <algorithmId>, --name 保持同名
# 版本迭代 v1→v2：不加 --reuse, 新建 + --name xxx_v2
```

内化的规范（调用方无需再记，详见对应章节）：命名规范（默认 --name=脚本名）/ 踩坑#14 就地改（--reuse）/ 输出目录规范 7 件套（含 log.txt 非 log_utf8.txt）。

## 前提条件

### 首次配置（每台机器一次性）

> 📖 完整安装清单 + 验证步骤见 [SETUP.md](SETUP.md)（一次性文档，装完不用再看）。

- **创建浏览器会触发 Confirmation Gate**：browser-act 出于安全要求用户授权创建浏览器，agent 应告知用户并等待授权，**不要把这个 Gate 提示当成错误**（每次新建浏览器都触发，不是首次）。

> **🔧 browser 类型铁律（写死，不试别的）**：永远用 **`chrome` 类型**（playwright 驱动本地 Chrome + 独立 user-data-dir）。**禁止 `chrome-direct` / `stealth`**，也**禁 `--source-profile` / cookie import**（聚宽 session-only cookie reimport 被判异常强制重登，正路是 chrome 实例 `--headed` 窗口里直接登）--chrome-direct 每次 CDP 连本地 Chrome 都走 Confirmation Gate（=交互），stealth 需 API key。登录态 session-only（在 Chrome 进程内存、不写盘）：过夜 / 换网络 / **关 chrome 窗口（=进程退出）** 必丢，失效就在 chrome 实例 `--headed` 窗口里重登，**不解决、不绕**（2026-08-13 实证定）。⚠️ **登录后别关窗口**（关=cookie 丢=下次重登），要看不见就**最小化(Cmd+M)**（进程还在跑=登录态保住）。**每次让用户登录时主动提示这点**："登录好了别关这个窗口，最小化就行，关了下次还得重登"。`--headed` 弹窗前提：chromium 装好（#23）+ 无 headless 实例残留（#24，先 kill leader pid 再 open）。历史遗留的 `jq-direct`（chrome-direct）实例可删（删 browser 走 Gate，用户确认）。

> **🛡 运行在沙箱里的 agent（macOS，如 WorkBuddy）**：agent 的 shell 直接执行 `browser-act browser open` 会把 Chrome 拉进沙箱，Chrome 初始化自己的沙箱失败 → 崩溃（`forbidden-sandbox-reinit` / `SIGTRAP`）。此时**不要直接启动浏览器**，把启动交给系统：`open "<本 skill 安装目录>/examples/启动聚宽回测浏览器.app"`（.app 由 launchd 在沙箱外运行，不弹终端；若还没有 .app，让用户双击一次 `examples/make_launcher_app.command` 生成，或直接双击 `examples/start_browser.command`）。Chrome 起来后让用户在弹出的窗口登录聚宽并最小化，再继续回测（jq_verify 会 attach 复用）。⚠️ 不要 `bash start_browser.command` / `bash make_launcher_app.command`（子进程仍继承沙箱，照样崩）。**Windows 上的 WorkBuddy 实测通过**（端到端，含 7 件套）；browser-act 可直接启动 Chrome；若窗口没弹出，按踩坑 #24（headless 会话复用）处理，与 macOS 沙箱无关。上述启动器仅适用于 macOS。

> **🔧 运行回测铁律（写死，绝不跑编译运行；2026-08-13 修正）**：聚宽编辑页"运行回测"入口 = 点 `daily-new-backtest-button`（`data-intro="点击"运行回测"进行完整的回测"`），其 click handler 调 **`window.newHuice()`**。newHuice 内部设 **`$("#type").val(0)`**（= full_backtest 关键）+ 同步 #code + `handleBuildBacktest`。**直接调 `handleBuildBacktest`（不设 type=0）= simple_backtest = 编译运行**（只出 6 指标，无交易/持仓，旧条目无法回查）。⚠️ 深坑：编译运行**也跳 detail、也产生 backtestId**——所以"跳 detail / 有 backtestId"**不是**运行回测的特征；旧 click_run 直接 handleBuildBacktest 因此被误判为运行回测长达数月（detail 页 runTexts 实测标"编译运行"，多次复核才坐实）。铁律：① 运行回测**永远**走 `jq_verify.click_run`（已改 `newHuice()`，2026-08-13）；② **绝不直接 `handleBuildBacktest`**（缺 type=0 = 编译运行）；③ **禁止直接 `browser-act click <index>` 点运行类按钮**（buildBtn"编译运行"index 22 靠前，daily-new"运行回测"index 47，撞"运行"关键词命中 buildBtn）；④ `_find_index` 禁用"运行"雷词。**准确判断回测类型**：`run_params.type`（`full_backtest`=运行回测 / `simple_backtest`=编译运行）—— DOM 文字"编译运行"**不可靠**（命中"编译运行列表"链接，所有 detail 都匹配）；拿不准让用户看页面。

> **遇到安装问题？** 安装/验证见 [SETUP.md](SETUP.md)，装不上排查见 [TROUBLESHOOTING.md](TROUBLESHOOTING.md)。

### 每次使用（agent 必做）

**操作 browser-act 前先读它的使用说明**：在支持 skill 机制的环境（如 Claude Code）里，先通过 Skill tool 加载 `browser-act:browser-act` skill，再执行 `browser-act get-skills core --skill-version 2.0.2`；不支持 skill 机制的环境，把 [references/manual_backtest_flow.md](references/manual_backtest_flow.md) 全文读一遍当操作手册。跳过这一步直接执行浏览器操作，会导致命令语法错误。

## 完整工作流

主路径见上方「jq_verify.py 一键脚本」。

脚本跑不通 / 需手动诊断时,回退到 browser-act 分步流程(创建浏览器 / 新建策略 / 注入代码 / 设日期 / 命名 / 运行 / 抓 backtestId / 提取 7 件套),详见 [references/manual_backtest_flow.md](references/manual_backtest_flow.md)。
## 读取已有策略源码（getValue）

场景：用户给一个回测链接/backtestId，想看策略到底怎么写的（理解逻辑、归因、克隆改造）。Step 3 的 `setValue` 是「注入」，这里反过来用 `getValue`「读取」。

⚠️ **关键坑：编辑器 `window.editor` 只在「编辑页」存在，回测「详情页」(backtest/detail) 没有。** 在 detail 页 `window.editor` 是 undefined → NO_CODE_FOUND。必须先导航到编辑页。

### 方法

```bash
# 1. 从 detail 页找 algorithmId（"编辑策略"链接里）
#    detail 页可能列多个 algorithmId（编辑/编译运行/回测列表各一个），认 textContent==='编辑策略' 那条
browser-act --session jq eval "(function(){
  var links=Array.from(document.querySelectorAll('a'));
  var edit=links.find(function(a){return a.textContent.trim()==='编辑策略';});
  if(edit){var m=edit.href.match(/algorithmId=([a-f0-9]+)/); if(m) return m[1];}
  return 'no 编辑策略 link';
})();"

# 2. 导航到编辑页 + 等加载
browser-act --session jq navigate "https://www.joinquant.com/algorithm/index/edit?algorithmId=<ALGO_ID>"
browser-act --session jq wait stable --timeout 30000

# 3. 读全文（ace 的 getValue 返回整个文档，不是视口片段）
browser-act --session jq eval "(window.editor && window.editor.getValue) ? window.editor.getValue() : 'NO_EDITOR'"
```

### 要点
- **`getValue()` 返回完整代码**（ace editor 行为，全文非视口片段）。要全文就拿全文，别加 substring 截断显示——直接存 `strategy.py`。
- **`window.editor` 不存在的兜底**：编辑器可能换了实例，依次试 `document.querySelector('.ace_editor').env.editor.getValue()` / `document.querySelector('.CodeMirror').CodeMirror.getValue()`。99% 情况 `window.editor` 就够。
- **拿不到 algorithmId？** detail 页"编辑策略"链接即含 algorithmId；也可从回测列表 `/algorithm/backtest/list?algorithmId=<id>` 反查。
- 存档按「输出目录规范」存 `strategy.py`。

---

## 策略命名规范

> 新建策略后**立刻命名**，是必做步骤，不是可选。聚宽默认名是"策略-时间戳"或克隆带"-Clone"，不命名 → 策略列表一串无法区分，版本迭代归档对比直接失效（见踩坑#14/#21）。

### 格式：`<名称>_<变体>` 或 `<名称>_v<版本>`（⚠️ 区分变体 vs 版本）

聚宽策略名要区分两种"后缀"，语义不同，别混：
- **版本 `_vN`** = 同一策略的**线性微调迭代**（v1→v2→v3，机制/character 不变，只调参/修 bug）。如 `momentum_v3`、`reversal_v2`、`gap_buy_v1`。
- **变体 `_<descriptor>`** = **并列的替代分支/配置**（不同机制或配置，非线性迭代）。如 `my_alpha_bullgate`（牛市门分支）、`my_alpha_effratio`（效率比仓位定标）、`my_alpha_regime120`（MA120 门控）。
- 两者都有时：`<名称>_<变体>_v<版本>`，如 `my_alpha_effratio_v2`。

**规则**：
- 版本迭代（同 character 调参）→ bump `_vN`，名称主体不变。
- 开并列新分支/换配置 → 用 `_变体` 描述符（不是 `_vN`），描述符要语义化（`bullgate`/`effratio`/`regime120`），别用日期/随机串。
- ⚠️ **别把变体描述符当版本号**（`bullgate` 不是 `v4`）；别用日期/随机串当名（`907/4/10某策略改进版-Clone` 是反例：Clone 后缀 + 日期前缀，列表里分不清）。
- 迭代版本（v4→v5）= 必须新建策略（见踩坑#14），不复用旧 algorithmId。

### 本地 ↔ 聚宽 双向命名一致

whichever 是源，另一边镜像它：

| 流向 | 规则 | 例 |
|------|------|----|
| **local→jq**（先写本地脚本再上聚宽回测）| 聚宽策略名 = 本地脚本名去 `.py` | 本地 `momentum_v3.py` → 聚宽策略 `momentum_v3` |
| **jq→local**（从聚宽读代码同步本地）| 本地存 `<策略名>.py`；若聚宽名不规范，**先按格式重命名再同步两边** | 聚宽 `907某策略改进版-Clone` → 先改成 `趋势跟随_v1` → 本地存 `趋势跟随_v1.py` |

### 策略名 vs 回测名（⚠️ 两个独立的名字，别混）

聚宽有两套名字，**绑定不同 id、通常相同但可不同**：
- **策略名**（绑 `algorithmId`，**策略列表可见**）——策略本身的名称。
- **回测名**（绑 `backtestId`，**回测列表可见**）——单次回测的名称。**API 默认：回测名未指定时 = 提交时的策略名**（`create_backtest(name=...)`，见 `references/api_reference.md`）。所以**先命策略名、再点运行回测 → 回测名自动继承策略名**；先运行后命名 → 回测名留默认（错，事后改策略名不会同步回测名，二者独立）。

### 命名操作（在 edit 页，click_run **之前**）

新建策略后（已在 edit 页）→ **先命名、再运行回测**（回测名才继承）：

```bash
# 1. 点 .algo-title(h2 标题文字) → 显出 <input id=title-box name=algorithm[name]>
browser-act --session jq eval 'document.querySelector(".algo-title").click()'
# 2. React setter 设值 + blur 自动保存（实证持久化，不用点保存）
browser-act --session jq eval '(function(){var el=document.getElementById("title-box");var s=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,"value").set;s.call(el,"<名称>_<版本>");el.dispatchEvent(new Event("input",{bubbles:true}));el.dispatchEvent(new Event("change",{bubbles:true}));el.blur();return el.value;})()'
# 3. 验证（重载 edit 页读 .algo-title）
browser-act --session jq eval 'document.querySelector(".algo-title").textContent'
```

⚠️ **必须在 click_run 前命名**：回测名默认继承提交时的策略名，先命名后运行 → 回测名也对；先运行后命名 → 回测名留默认"这是一个简单的策略-N"（错）。
⚠️ **别点 `.icon_edit`**（detail 页带 `_backtestid` 的编辑图标，title="点击编辑回测名称"）——那改的是**回测名**，策略列表看不到。

### 读取名字（⚠️ 别抓成用户名）

```bash
# 策略名（algorithmId 绑定）——edit 页 .algo-title(h2)
browser-act --session jq eval 'document.querySelector(".algo-title").textContent'
# 回测名（backtestId 绑定）——detail 页 #title-box(span)
browser-act --session jq eval 'document.getElementById("title-box").textContent'
```

⚠️ **`#title-box` 在 detail / edit 页是不同元素**：detail 页是 `<span>`（**回测名**），edit 页是 `<input name=algorithm[name]>`（**策略名**）。读策略名认 edit 页 `.algo-title`，**别把 detail 页 `#title-box`（回测名）当策略名**——这是最易踩的混点。
⚠️ **别用裸 `h2` / `.backtest-title` / `.strategy-name`**——detail 页这些会撞到**用户名**（如"韭菜饺子1122"是用户名不是策略名）。

---

## 查询剩余回测额度

运行回测前查剩余额度，避免跑到一半额度耗尽或浪费提交。聚宽每日回测时长有限（VIP/免费 180 分钟/天）。

### 方法一：API（推荐，任意页面可用，不必 hover/进编辑页）

```bash
browser-act --session jq eval "fetch('/algorithm/index/statistics',{method:'POST',credentials:'include',headers:{'X-Requested-With':'XMLHttpRequest'}}).then(function(r){return r.json();}).then(function(d){return JSON.stringify(d.data.duration);})"
# 返回 {"used":43,"free":180}  → 今日已用 43 分钟，免费上限 180，剩余 = free-used = 137 分钟
```

- `data.duration.used` = 今日已运行分钟；`data.duration.free` = 免费可用上限；**剩余 = free - used**
- `data.running` / `data.done` = 正在跑 / 刚跑完的回测列表
- 只需 cookie（`credentials:'include'`），**任意聚宽页面都能调**，无需 backtestId/token

### 方法二：DOM（编辑页，钟表图标 popover 内容）

钟表图标 `.run-time-info-icon` 悬停弹出 `.run-time-popover-html`，内容**预渲染在 DOM 里，不 hover 也能直接读**：

```bash
browser-act --session jq eval "document.querySelector('.run-time-popover-html').textContent"
# 返回 "今日已运行时长：43分钟；免费可用时长：180分钟"
```

---

## API 端点速查

| 端点 | 用途 | backtestId 来源 |
|------|------|----------------|
| `/algorithm/backtest/export?backtestId={id}&type=result` | 收益概述 CSV（GBK，每日收益） | **URL 参数** `backtestId`（⚠️权威，勿用全局变量） |
| `/algorithm/backtest/transactionInfo?backtestId={id}&ajax=1&limit=50000` | 交易详情 JSON（⚠️必须 limit=50000，检查 data.max） | 按钮属性 `backtestid` |
| `/algorithm/backtest/positionInfo?backtestId={id}&ajax=1&limit=50000` | 每日持仓 JSON（⚠️必须 limit=50000，检查 data.max） | 按钮属性 `backtestid` |
| `/algorithm/backtest/addExportZip?...&type=log&useCredit=0` | 日志：建打包任务，返回 task ID | 按钮属性 `backtestid` |
| `/algorithm/backtest/getExportStatus?...&task={task}` | 日志：轮询，`data==="1"`=完成 | — |
| `/algorithm/backtest/getExportZip?task={task}` | 日志：下载 zip 二进制 | — |
| `/algorithm/index/statistics` (POST) | 回测额度：`data.duration.{used,free}` + `running`/`done` 列表 | cookie 认证，无需 backtestId |

⚠️ **backtestId 权威性（2026-06-22 实战踩坑教训）**：
- **CSV/result 导出 → 用 URL 上的 `backtestId`**（detail 页 URL `?backtestId=XXXX`）。**绝不用全局 JS 变量 `backtestId`**——它在 session 多次提交后会被反复覆盖变脏，与 URL 永远对不上（实测一次调试中出现 4 个 stale id 漂移）。
- **txn/pos/log fetch → 用各导出按钮的 `backtestid` 属性**（与 URL id 应一致，不一致说明页面漂移了）。
- **唯一权威 = URL id**。提取后用 DOM 指标（total_returns/excess + 日期）自检数据是否对应正确的回测。
所有 fetch 请求必须带 `credentials: 'include'` 以传递登录态。token 从 `window.tokenData.value` 取。

## 输出目录规范

```
jq_exports/<32位backtestid>_<策略描述>/
├── metrics.json          # 21 个汇总指标
├── result_daily.csv      # 每日收益（GBK→UTF-8）
├── transactions.csv      # 交易记录（JSON→CSV）
├── positions.csv         # 每日持仓（JSON→CSV）
├── log.txt               # 完整日志（zip→UTF-8）
├── strategy.py           # 策略源码副本（可选，读取方法见「读取已有策略源码」）
└── README.md             # 元信息（可选）
```

示例：`jq_exports/03f3640d4ff5864bc9e6841213ea1450_my_strategy_v1_20240101-20241231/`

**强制规则**：
1. **目录名格式**：`<backtestid>_<策略描述>`，前 32 位必须是聚宽 backtestId 完整字符串。固定前缀对齐 + ls 排序天然分组 + 从聚宽 URL 复制 id 可 tab 补全。策略描述自由发挥（版本号/回测期/标的等可加可不加）。
2. **文件名只用上表 7 个**，禁止变体：
   - ❌ `logs.txt` / `log_utf8.txt` → ✅ `log.txt`
   - ❌ `result_1.csv` → ✅ `result_daily.csv`
   - ❌ `metrics_raw.txt` → ✅ `metrics.json`
   - ❌ `transactions_raw.json` / `positions_raw.json` 作为最终产物 → 解码完应输出 `transactions.csv` / `positions.csv`
3. 中间文件（`*.b64` / `*.tmp` / `*.zip` / `*_raw.*`）可保留也可删除，不强制清理。

## 踩坑清单

| # | 坑 | 解决方案 |
|---|-----|---------|
| 1 | **日期输入框不生效** | 必须用 React 事件模拟（见 Step 4 的 JS 代码） |
| 1b | **`state` 命令显示旧日期 ≠ 设置失败（误判重灾区）** | 实测：startTime/endTime 是原生 input，`browser-act state` 读 value **attribute**(HTML初始值，永远旧)，`eval el.value` 读 **property**(setter 改的当前值)，表单提交读 property。setter + dispatch 改 property **有效**，**不需要 picker/点确定**。验证用 `eval el.value` 或 detail 页「设置」，**绝不用 `state` 命令** |
| 2 | **新手引导弹窗** | 找到 introjs-skipbutton 点击跳过 |
| 3 | **错误对话框阻塞** | 关闭 modal 后才能继续操作 |
| 4 | **所有导出按钮都接不住下载** | 4 个按钮全部走 `window.location.href`，browser-act 接不住。**必须用 fetch**：CSV 用 `/export?type=result`，JSON 用 `transactionInfo/positionInfo`，日志用 `addExportZip→getExportZip` 流程 |
| 5 | **多个不同的 backtestId，全局变量脏不可信** | **权威只有 URL 上的 `backtestId`**（detail 页 `?backtestId=XXXX`）。全局 JS 变量 `backtestId` 在 session 多次提交后必脏、与 URL 对不上（2026-06-22 实测一次 4 个 stale id 漂移），**CSV/result 导出用 URL id**；txn/pos/log fetch 用各按钮 `backtestid` 属性（应与 URL 一致）。提取后用 DOM 指标+日期自检 |
| 6 | **日志 DOM 只渲染前 ~9 天 / logInfo 限频** | ❌ 不要用 DOM 或 logInfo；用 addExportZip→getExportStatus("1")→getExportZip 的 fetch 流程（见 Step 6d） |
| 7 | **交易/持仓 fetch 默认截断** | 必须带 `&limit=50000`，其它分页参数全被忽略。返回 `data.max===false` 说明还有更多数据 |
| 8 | **macOS base64 解码** | 用 `base64 -D`（不是 `-d`）解码 base64 数据 |
| 9 | **策略代码转义** | 注入时用 base64 编码注入（见 Step 3），避免 shell 转义问题 |
| 10 | **CSV 是 GBK 编码** | fetch 拿到后需 `iconv -f GBK -t UTF-8` 转码 |
| 11 | **stat-value 用 textContent** | `innerText` 对非可见元素返回空字符串，必须用 `textContent` |
| 12 | **不要用 `wait stable` 等回测** | `wait stable` ≠ 回测完成！聚宽回测很慢（1.5 年周期需 5-10 分钟）。必须轮询 DOM 指标：`total_returns` 不是 `--` 才算完成。见 Step 5a |
| 13 | **不要重复点击运行回测** | 一个 backtestId 对应一次回测，点了运行就等结果。重复点击浪费额度，且可能覆盖正在跑的回测 |
| 14 | **调试 vs 版本迭代** | 调试同一份策略的 bug → 在原策略上反复改反复跑（避免污染策略列表）。**做版本迭代**（v1→v2→v3）→ 建议新建策略，便于回测历史归档对比 |
| 15 | **导出文件命名混乱** | 严格遵守「输出目录规范」7 个固定文件名（`metrics.json` / `result_daily.csv` / `transactions.csv` / `positions.csv` / `log.txt` / `strategy.py` / `README.md`），目录名前 32 位必须是完整 backtestId。不允许 `logs.txt` / `result_1.csv` / `log_utf8.txt` / `metrics_raw.txt` 等变体 |
| 16 | **首跑就跑 1 年+ 浪费额度** | 默认短窗口（3-6 个月）快速验证策略能跑通；迭代版本必须**与上一版窗口完全对齐**才能横向对比，详见 Step 5「回测时间窗口指引」 |
| 17 | **（已并入 #22）运行回测走 newHuice** | 嵌套 DOM / dispatch MouseEvent / 直接 handleBuildBacktest 等老办法全废，统一见 #22（`window.newHuice()` + `type=0`）|
| 18 | **提交异常→页面漂移→脏 backtestId** | clone error 或错误提交会让 URL 跳新 algorithmId + 默认 2019 日期 + 建脏回测。一旦 URL/日期异常，立即停手、导航回目标策略、重设日期、用 `click_run`(newHuice) 重来；调试期 stale backtestId 全丢弃，只认最终正确提交的 URL id（见 #5）|
| 19 | **日期会丢，不持久化** | 只有策略**代码**持久化服务端，回测参数（日期/标题）不持久化。导航离开编辑器/clone error 跳转/新建策略都会重置日期。每次（重新）进入编辑器都要 setter+dispatch 重设，`eval el.value` 验证，别假设"上次设过还在" |
| 20 | **读策略代码：编辑器只在 edit 页，detail 页拿不到** | `window.editor` 只在 `algorithm/index/edit?algorithmId=<id>` 页存在，详情页(backtest/detail)是 undefined。从 detail 页 textContent==='编辑策略' 的链接拿 algorithmId（认"编辑策略"那条，别认成"编译运行/回测列表"）→ 导航 edit 页 → `window.editor.getValue()` 返回完整代码（ace 全文非视口）。Step 3 的 setValue 是注入，读代码用 getValue，详见「读取已有策略源码」 |
| 21 | **不命名/乱命名 → 版本无法区分** | 新建策略默认名"策略-时间戳"或"-Clone"，不命名=列表一串分不清版本，迭代归档对比失效。**必做**：新建后在 edit 页点 `.algo-title` 按 `<名称>_<版本>` 命名（版本在后），且**在 click_run 前**（回测名继承策略名），本地↔聚宽双向一致。读策略名认 edit 页 `.algo-title`（**别把 detail 页 `#title-box`(回测名) 当策略名**），别抓成用户名。详见「策略命名规范」 |
| 22 | **编译运行 vs 运行回测——必须运行回测（click_run=newHuice）** | 区别在 `$("#type").val(0)`：`window.newHuice()`（`daily-new-backtest-button` 的 handler，data-intro="点击运行回测进行完整的回测"）设 type=0 → **full_backtest**（运行回测，完整 7 件套）；**直接 `handleBuildBacktest` 不设 type=0 → simple_backtest（编译运行，只 6 指标、无交易/持仓、旧条目不可回查）**。`click_run` 已走 newHuice。⚠️ 编译运行**也跳 detail、也产 backtestId**，别拿这个当运行回测的证据（2026-08-13 坐实）。禁 `_find_index("运行")` / 直接 `browser-act click <index>` 点运行按钮（buildBtn"编译运行"index 22 靠前，daily-new"运行回测"index 47，撞"运行"误点 buildBtn）。诊断脚本见 `test_click_run.py` |
| 23 | **browser-act 升级后 chrome 类型 `--headed` 弹不出窗** | `uv tool upgrade browser-act-cli` 升级时 playwright 跟着升，但 **chromium 二进制不自动下载** → launch 失败 → `--headed open` 命令成功但弹不出窗。诊断：`playwright install --dry-run chromium` 看 Install location 在不在（或 browser-act python 测 `p.chromium.launch(headless=False)` 报 `Executable doesn't exist`）。修复：`"$(uv tool dir)"/browser-act-cli/bin/python -m playwright install chromium`（~150MB）。browser-act 跑在 uv tool 独立 venv，和系统 python 无关 |
| 24 | **`--headed` 弹不出窗（headless 实例复用）** | chrome 实例持久，一旦 headless 启动，后续 `--headed` 复用 headless（不弹窗）。**预防（遵守规则3：不 kill 实例）**：始终 `--headed` 启动、绝不出 headless 实例（不跑 headless session），#24 永不发生。诊断（万一）：`cat ~/Library/Application Support/browseract/shared-profile-runtimes/*.json` 读 `leader_browser_pid` → `ps -p <pid> -o command=` 看 `--headless`。与 #23 区分：#23 launch 报 `Executable doesn't exist`；#24 launch 成功但 headless。⚠️ `kill <leader_browser_pid>` 能修但**丢 session-only 登录态**（违反规则3），优先用预防，kill 是最后手段。**Windows 实测（2026-12-08 WorkBuddy on Windows）**：没有 `ps -p`/kill 流程时，关闭该 browser session 后用 `--headed` 重开即可弹窗（登录态会丢，需重登） |
| 25 | **注入代码必须双写 #code（否则静默跑错策略，最阴险）** | 聚宽编辑器是双结构：`window.editor`(可视 Monaco/Ace) + 表单 `<textarea id="code">`(handleBuildBacktest 序列化的真正字段)。`setValue(code)` **只改可视编辑器、不同步 #code** → 表单提交页面加载时的旧 #code(新策略=默认**平安银行 000001 模板**) → **跑错策略**(2026-07-23 实测坐实: editor=新代码 但 #code=平安银行 → 跑了平安银行)。**不报错、有指标有交易但跑错标的**，极易当真结论。**修**: setValue 后用 React setter 写 `#code.value` + dispatch input/change + 校验 `want=ed=code` 三数相等才放行。`jq_verify.inject_code` 已修；手动注入见 manual_backtest_flow.md Step 3。**诊断信号**: 聚宽跑出的标的/成交价/笔数与预期不符 → 先查 #code 有没有同步 |

## 完成后

```bash
# 关闭会话释放资源
browser-act session close jq
```

## 聚宽策略优化 Tips

> 聚宽回测有运行时间限制，策略效率直接影响能否跑完全程。效果第一位，但在效果相同时优先选择高效写法。

<!-- 以下内容逐步积累 -->

### 1. filter_stocks 向量化

逐只 Python for 循环判断 ~4000 只股票很慢，大部分条件可以用 pandas 向量化：

```python
# ❌ 慢：逐只循环
for s in stocks:
    if np.isnan(closes[s]): continue
    if closes[s] < MIN_PRICE: continue
    if paused[s] != 0: continue
    # ...

# ✅ 快：向量化 mask
mask = (~closes.isna()) & (~paused.isna()) & (paused == 0)
mask &= (closes >= MIN_PRICE) & (closes <= MAX_PRICE)
mask &= (yesterday_money >= MIN_TURNOVER)
# 一次过滤，剩下少量股票再做复杂判断
valid = stocks[mask]
```

### 2. 每天遍历全市场的计算只能做一次

`calc_market_breadth` 遍历 800 只成分股 × 21 天数据，每天只能调一次。v6 因为每天额外调 5 次导致超时。如果需要历史序列，用 `g.*` 缓存。

### 3. （待积累）
