# browser-act 手动分步回测流程(回退用)

> jq_verify.py 一键脚本跑不通 / 需手动诊断时才用本流程。主路径见 SKILL.md「jq_verify.py 一键脚本」章节。

> 以下为 browser-act 在聚宽网站手动执行回测的完整 7 步(创建浏览器 / 新建策略 / 注入代码 / 设日期 / 命名 / 运行 / 抓 backtestId / 提取 7 件套产物)。
## 完整工作流

### Step 1: 创建浏览器

需要用户确认后执行：

```bash
# 创建 chrome 浏览器（不 --source-profile：聚宽 session-only cookie 会被判异常强制重登）
browser-act browser create --name "jq-backtest" --type chrome \
  --desc "聚宽网站自动化回测"

# 创建后 --headed 弹窗，手动登录聚宽（登录态进实例内存，session-only）
browser-act --session jq browser open <BROWSER_ID> "https://www.joinquant.com/user/login" --headed
# 用户在弹出窗口登录聚宽，登录后【别关窗口，最小化】（关=进程退出=cookie 丢=下次重登）
```

### Step 2: 新建策略

```bash
# 打开策略列表
browser-act --session jq browser open <BROWSER_ID> "https://www.joinquant.com/algorithm/index/list"
browser-act --session jq wait stable
browser-act --session jq state

# 点击"新建策略" → "股票策略"
browser-act --session jq click <NEW_BTN_INDEX>
browser-act --session jq click <STOCK_STRATEGY_INDEX>
browser-act --session jq wait stable

# 跳过新手引导（如果出现 introjs-skipbutton，点击跳过）
```

### Step 3: 注入策略代码

> 反向操作「读取已有策略源码」(`getValue`) 见本文末「读取已有策略源码」section。

```bash
browser-act --session jq eval "(function() {
  var code = \"策略代码（需转义引号和换行）\";
  if (window.editor) {
    window.editor.setValue(code);
    // ⚠️ 必须双写 #code（踩坑#25），否则表单提交旧代码→静默跑错策略
    var ce = document.getElementById('code');
    var s = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set;
    s.call(ce, code);
    ce.dispatchEvent(new Event('input', { bubbles: true }));
    ce.dispatchEvent(new Event('change', { bubbles: true }));
    return 'OK: want=' + code.length + '|ed=' + window.editor.getValue().length + '|code=' + ce.value.length;
  }
  return 'Editor not found';
})();"
```

**转义规则**：策略代码中的 `"` → `\"`，换行 → `\n`，`'` 保持不变（外层用双引号包裹）。

### Step 4: 设置回测参数

⚠️ **关键坑**：聚宽使用 React date picker，直接 `input` 命令只改显示值，不触发 React 状态更新。必须用 JavaScript 模拟：

```bash
browser-act --session jq eval "(function() {
  var setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
  var startInput = document.getElementById('startTime');
  var endInput = document.getElementById('endTime');

  setter.call(startInput, '2020-01-01 00:00:00');
  startInput.dispatchEvent(new Event('input', { bubbles: true }));
  startInput.dispatchEvent(new Event('change', { bubbles: true }));

  setter.call(endInput, '2023-12-31 23:59:59');
  endInput.dispatchEvent(new Event('input', { bubbles: true }));
  endInput.dispatchEvent(new Event('change', { bubbles: true }));

  return 'Set: ' + startInput.value + ' to ' + endInput.value;
})();"
```

**命名（必做，且在 click_run 前）**：在 edit 页点 `.algo-title` 标题文字 → 显 `#title-box` input → 设 `<名称>_<版本>`（版本在后）+ blur 自动保存。**必须在点运行回测前命名**——回测名默认继承策略名，先命名后运行 → 回测名也对（详见「策略命名规范」）。不命名不跑回测。

#### ✅ 验证日期：用 `eval` 读 `el.value`(property)，绝不用 `state` 命令(读 attribute)

**实测根因（2026-06-16 闭环验证 backtestId=8d4432d4）**：聚宽 startTime/endTime 是**原生 input（无 React fiber）**，setter + dispatch input/change 改的是 value **property**（当前值，表单提交读这个），但 `browser-act state` 命令读的是 value **attribute**（HTML 初始值，setter 改不动，永远显示页面加载时的旧日期）。

| 工具 | 读什么 | setter 后 |
|---|---|---|
| `browser-act state` 命令 | value **attribute**（HTML初始值） | 永远显示旧日期 ❌ 会骗你 |
| `browser-act eval el.value` | value **property**（当前值） | 显示新值 ✓ 可靠 |
| 表单提交 serialize | value **property** | 用新值 ✓ |

**铁律**：
1. setter + dispatch input/change 改 property **完全有效**，提交后 detail 页「设置」周期 = property 值。**不需要走 picker / 点"确定"**（2026-06-16 实测推翻了早期"React 覆盖 DOM / 时序竞争"的错误猜测）。
2. 设值后**用 `eval` 读 `el.value` 验证**（property，可靠）。**绝不用 `browser-act state` 命令**——它读 attribute，永远显示页面初始日期，会让你误判"没设上"而反复重设。
3. 终极确认 = 提交后 detail 页顶部「设置：日期」文本（服务端返回，最权威）。
4. **日期会丢，每次（重新）进入编辑器都要重设**：只有策略**代码**持久化在服务端，回测参数（日期/标题）**不持久化**——导航离开编辑器再回来、`handleBuildBacktest` 报错触发页面跳转、新建策略，都会把日期重置成默认（2019 或默认区间）。**别假设"上次设过还在"**：每次新鲜打开编辑器页都要 setter+dispatch 重设一遍并用 `eval el.value` 验证（2026-06-22 实测：clone error 后页面漂走，回来日期已被重置）。

```bash
# 设值后用 eval 读 property 验证（注意是 .value property，不是 state 命令！）
browser-act --session jq eval "JSON.stringify({start:document.getElementById('startTime').value,end:document.getElementById('endTime').value})"
```

> 真实教训：曾因 `browser-act state` 显示 2019（新建策略的初始 attribute）误判"日期重置"，把诊断方向带偏去反复改设置方法，掩盖了真正的 bug（策略 0 交易）。实际 property 和提交从头到尾都是对的。**判日期，信 `el.value`(property) 和 detail 页「设置」，不信 `state` 命令(读 attribute)。**

### Step 5: 运行回测

> **⚠️ 执行前必须向用户确认回测周期：**
>
> - 回测耗时与策略复杂度、周期长度都相关，无法预估
> - 聚宽免费用户每日有回测时长限制（180分钟）
> - 告知用户回测周期，确认后再执行
> - **运行前查剩余额度**（见「查询剩余回测额度」）：`POST /algorithm/index/statistics` → `data.duration.{used,free}`，剩余不足先告知用户别盲目提交

#### 回测时间窗口指引（决定起止日期前先看这里）

**优先级**：**用户明确指定 > 与之前版本对齐 > 默认短窗口**

1. **用户指定了周期** → 直接用，不要擅自调整
2. **用户没指定，但是在迭代已有策略**（v2 改 v1，调参对比等）：
   - **默认与上一版回测窗口完全一致**（同起止日期），方便横向对比指标
   - **例外**：用户明确说"想看长周期表现"或"在新一年表现如何" → 才扩展时间
   - ⚠️ 时间窗口不一致 = 没法判断改进是否有效，这是迭代里最容易踩的坑
3. **用户完全没说 + 全新策略，没历史可对齐** → 默认跑**短窗口（最近 3-6 个月）**，告诉用户原因后开跑：
   - 短窗口快速验证策略能跑通、信号能触发、没明显 bug
   - 跑通之后再问用户要不要扩展到更长周期（如 1-3 年）做正式评估
   - ⚠️ 不要默认就跑 1 年以上：免费用户日额度 180 分钟，复杂策略一次就吃掉一半

**周期选择参考**：
| 策略类型 | 验证窗口（首跑） | 评估窗口（正式） |
|---------|---------------|---------------|
| 高频/日内/择时 | 1 个月 | 6 个月 - 1 年 |
| 短线（持仓 < 5 天） | 3 个月 | 1-2 年 |
| 中线（持仓周/月） | 6 个月 | 2-3 年 |
| 趋势/低频 | 1 年 | 3-5 年 |

```bash
# 运行回测 = window.newHuice()（daily-new-backtest-button 的 click handler）
# newHuice 内部设 $("#type").val(0)（= full_backtest 关键）+ 同步 #code + handleBuildBacktest。
# ⚠️ 绝不直接 handleBuildBacktest（缺 type=0 = 编译运行/simple_backtest，只 6 指标、无交易/持仓）。
#    禁 .click()/dispatch MouseEvent（聚宽改版后失效）；禁 browser-act click <index>（撞"运行"误点 buildBtn=编译运行）。
# 主路径直接用 jq_verify.click_run（已封装 newHuice）；手动诊断才用下面 eval：
browser-act --session jq eval "window.newHuice()"

# 点击后等页面跳转到 detail URL（说明回测已提交，通常 1-3 秒）
# 跳转后 URL 格式: https://www.joinquant.com/backtest/detail?backtestId=XXXX
# ⚠️ 立刻从 URL 记下这个 backtestId——它是后续所有操作的【唯一权威 id】
#    （全局 JS 变量 backtestId 在 session 多次提交后会变脏、与 URL 永远对不上，不可信，见 Step 6 / 踩坑#5）
sleep 3
browser-act --session jq eval "(location.href.match(/backtestId=([a-f0-9]+)/)||[])[1] || 'no backtestId in URL'"
```

#### 5a. 判断回测状态（⚠️ 不要用 `wait stable`）

`wait stable` 只检测页面元素不变化，**不代表回测完成**。聚宽回测很慢（1.5 年周期可能需要 5-10 分钟），必须轮询检查。

**正确方法：记住 backtestId，轮询 DOM 指标判断完成**

```bash
# 每隔 30s 检查一次，最多等 10 分钟
sleep 30

# 检查状态
browser-act --session jq eval "(function(){
  // 1. 检查是否失败
  var body = document.body.innerText;
  if (body.indexOf('回测失败') !== -1) return 'FAILED';

  // 2. 检查指标是否有值（不是全 --）
  var vals = document.querySelectorAll('div.stat-value');
  var first = '';
  vals.forEach(function(el){ if(el.id === 'total_returns') first = el.textContent.trim(); });
  if (first && first !== '--') return 'COMPLETED:' + first;

  // 3. 还在跑
  return 'RUNNING';
})();"
```

三种结果：
| 返回值 | 含义 | 下一步 |
|--------|------|--------|
| `COMPLETED:36.9%` | 跑完了 | 进入 Step 6 提取数据 |
| `RUNNING` | 还在跑 | 等 30s 后重试，或考虑取消止损 |
| `FAILED` | 失败了 | 点日志 tab 看报错 |

#### 5a-1. 取消回测（止损机制）

如果发现日期设错、周期过长、或策略有明显 bug，可以在运行中取消止损，避免浪费额度。

**取消按钮**：`<button id="cancel-backtest-button">取 消</button>`，只在回测运行中可见（完成状态隐藏）。

**取消方法**：

```bash
# 方法1：点 DOM 按钮（运行中状态）
browser-act --session jq state | grep -i cancel  # 找 cancel-backtest-button 的 index
browser-act --session jq click <CANCEL_BTN_INDEX>

# 方法2：直接调 JS 函数（无需找 index）
browser-act --session jq eval "window.cancel()"
```

**底层 API**（供 fetch 直接调用）：
- 端点：`POST /algorithm/index/cancel`
- 参数：`backtestId=XXX`（全局变量 `backtestId`）

**取消后效果**：
- 页面显示"已取消"
- 停止轮询进度
- **额度影响**：未验证——可能是按提交次数（取消也扣），也可能是按实际运行时长（取消能止损）。下次取消时观察额度变化确认。

> ⚠️ **取消只适用于"运行中"状态**：已完成的回测点取消无效。提交前发现错误应直接改参数重设，不需要取消。

#### 5b. 回测失败排查

```bash
# 点日志 tab
browser-act --session jq click <logs_tab_index>

# 读日志首尾各 3K（错误可能在尾部，单看头部会漏）
browser-act --session jq eval "(function(){
  var el = document.getElementById('log');
  if (!el) return 'no log';
  var log = el.textContent;
  if (log.length < 6000) return log;
  return log.slice(0, 3000) + '\n...[middle truncated]...\n' + log.slice(-3000);
})();"
```

**判断升级时机**：上面 6K 字符里有 `Error / Traceback / Exception / 失败` 等关键词 → 大概率命中错误，无需走完整日志 zip 流程；都没有 → 错误可能在中段被截断，升级到 Step 6d 的异步打包流程。

常见失败原因：
- `Invalid option 'use_real_data'` → 拼写错误，应为 `use_real_price`
- `name 'xxx' is not defined` → 变量未定义
- 回测超时 → 策略太重，需优化（减少 get_price 调用、缩小候选池等）

#### 5c. ⚠️ 重要注意事项

1. **不要重复点击运行**：一个 backtestId 对应一次回测，点了运行就等结果，不要取消重来
2. **不要中途离开**：保持 browser-act session 活跃，轮询直到完成或失败
3. **多等一会儿**：聚宽回测本身就慢，1.5 年周期 + 复杂策略可能 5-10 分钟，耐心等
4. **按钮点击方式错会引发连锁脏状态**：若运行按钮没按 Step 5 的内层 div dispatch 方式点（而是点了外层 `<a>` 或直接调函数），轻则静默无效，重则 clone error → 页面漂到新 algorithmId + 默认日期 + 建脏回测。一旦发现 URL 跑到陌生的 algorithmId 或日期变回默认，说明已经漂移——立即停手，导航回目标策略，重设日期，用正确的内层 div 点击方式重来。调试期间产生的多个 stale backtestId 全部丢弃，只认最终正确那次提交的 URL id。

### Step 6: 提取数据（5 个数据源，全部用 fetch）

⚠️ **权威值一律从页面 DOM 读 / 平台接口拿，不要用每日数据自己重算指标。**
⚠️ **所有 4 个导出按钮都走 `window.location.href` 触发下载，browser-act 自动化浏览器接不住，文件永远不落地。必须用 fetch。**

#### 下载策略（按 token 效率优先）

不要每次都拉全 5 件套。按场景按需下：

| 场景 | 必下 | 按需下 | 不下 |
|------|------|--------|------|
| **回测成功**（一般分析） | `metrics.json` + `transactions.csv` | `result_daily.csv`（画净值曲线时）/ `positions.csv`（看仓位变化时）/ `log.txt`（debug 策略行为时） | — |
| **回测失败** | DOM 日志首尾 3K（先看） | `log.txt`（首尾找不到错误时升级到 zip） | 其他 4 个（崩了没意义） |
| **结果存档**（长期保留） | 全 5 件套 | — | — |

**判断顺序**：先用最便宜的方式（DOM 日志首尾 3K ≈ 1K token）→ 命中错误关键词（Error/Traceback/Exception/失败）就停 → 否则升级到完整 log zip 流程（≈5K token）。

文件命名严格遵守「输出目录规范」7 个固定名，不允许变体。

先拿 3 个关键值：

```bash
browser-act --session jq eval "(function() {
  // url_id: 从 URL 取，是【唯一权威 id】，用于 CSV/result 导出（全局变量 backtestId 不可信，见踩坑#5）
  // 按钮上的 backtestid: 每个 zip 导出按钮各有不同的 ID，用于 txn/pos/log fetch
  // token: 异步打包流程必需
  var urlId = (location.href.match(/backtestId=([a-f0-9]+)/)||[])[1] || 'not found';
  return JSON.stringify({
    url_id: urlId,
    global_backtestId: typeof backtestId !== 'undefined' ? backtestId : 'not found',
    token: window.tokenData ? window.tokenData.value : 'no token',
    btid_log: document.getElementById('export-log-button') ? document.getElementById('export-log-button').getAttribute('backtestid') : 'n/a',
    btid_txn: document.getElementById('export-transaction-button') ? document.getElementById('export-transaction-button').getAttribute('backtestid') : 'n/a',
    btid_pos: document.getElementById('export-position-button') ? document.getElementById('export-position-button').getAttribute('backtestid') : 'n/a'
  });
})();"
# ⚠️ 一致性自检：url_id 应与各按钮 backtestid 一致（都是同一次提交的 id）。
#    若 global_backtestId 与 url_id 不一致 → 全局变量已脏，**只用 url_id**，丢弃 global_backtestId。
```

#### 6a. 收益概述指标（DOM 提取）— 21 个指标

```bash
browser-act --session jq eval "(function() {
  var vals = document.querySelectorAll('div.stat-value');
  var result = {};
  vals.forEach(function(el) {
    if (el.id) result[el.id] = el.textContent.trim();
  });
  return JSON.stringify(result);
})();"
```

#### 6b. 收益概述 CSV（fetch `/algorithm/backtest/export?type=result`）

CSV 是 GBK 编码的每日收益数据。用 fetch 拿 arrayBuffer → base64 → 宿主机解码：

```bash
browser-act --session jq eval "(function(){
  var bid = (location.href.match(/backtestId=([a-f0-9]+)/)||[])[1];  // 从 URL 取，不要用全局变量（见踩坑#5）
  return fetch('/algorithm/backtest/export?backtestId='+bid+'&type=result',{credentials:'include'})
    .then(function(r){return r.arrayBuffer();})
    .then(function(buf){
      var b=new Uint8Array(buf),s='',i=0;
      while(i<b.length){s+=String.fromCharCode.apply(null,b.subarray(i,i+8192));i+=8192;}
      window.__csvB64=btoa(s);
      return 'CSV ready: '+buf.byteLength+' bytes';
    });
})();"
# 取 base64 → 解码 → 转 UTF-8
browser-act --session jq eval "window.__csvB64" > /tmp/csv.b64
base64 -D < /tmp/csv.b64 > /tmp/csv.raw
iconv -f GBK -t UTF-8 /tmp/csv.raw > result_daily.csv
```

#### 6c. 交易详情 / 每日持仓（fetch JSON）

⚠️ **必须带 `&limit=50000`**，否则默认截断到 ~163 持仓行 / ~200 笔交易（`pageIndex`/`page`/`offset`/`start`/`pageSize` 全被忽略，只有 `limit` 生效）。
返回的 `data.max` 字段：`false`=数据被截断（还有更多），需加大 limit 重试。

```bash
# 交易详情
browser-act --session jq eval "(function() {
  var btid = '按钮上的backtestid';
  return fetch('/algorithm/backtest/transactionInfo?backtestId='+btid+'&ajax=1&limit=50000', {credentials:'include'}).then(function(r){return r.text();});
})();"
# 每日持仓（把 transactionInfo 换成 positionInfo）
```

#### 6d. 日志（异步打包 zip —— ⚠️ 最关键，debug 必需）

❌ **不要用 DOM 提取**：`document.getElementById('log').innerText` 只渲染**开头 ~9 天**，聚宽故意截断。
❌ `logInfo` API 一直「系统繁忙」（限频），不可靠。
❌ **点导出按钮也不会下到 ~/Downloads**：同其他按钮，走 `window.location.href`。

✅ **正确方法**：在 session 内用 fetch 自己走完整异步打包流程（源码逻辑来自 cdn 的 `detail.min.js`）：
`addExportZip` 建任务 → 轮询 `getExportStatus` 直到 `data==="1"`（打包完成；`false`=还在打包继续轮询；`"2"`=没有日志）→ `fetch getExportZip` 拿 arrayBuffer → 分块 base64 → 宿主机解码。

```bash
# 一次 eval 跑完全流程，结果存 window.__logDone / window.__logZipB64
browser-act --session jq eval "(function(){
  var token = window.tokenData.value, btid = '日志按钮的backtestid';
  window.__logDone = null;
  function b64(buf){var b=new Uint8Array(buf),s='',i=0;while(i<b.length){s+=String.fromCharCode.apply(null,b.subarray(i,i+8192));i+=8192;}return btoa(s);}
  fetch('/algorithm/backtest/addExportZip?ajax=1&token='+token+'&backtestId='+btid+'&type=log&useCredit=0',{credentials:'include'})
    .then(function(r){return r.json();}).then(function(res){
      var task=res.data, tries=0;
      (function poll(){ fetch('/algorithm/backtest/getExportStatus?ajax=1&token='+token+'&task='+task,{credentials:'include'})
        .then(function(r){return r.json();}).then(function(s){ tries++;
          if(typeof s.data==='string' && parseInt(s.data)===1){
            fetch('/algorithm/backtest/getExportZip?task='+task,{credentials:'include'})
              .then(function(r){return r.arrayBuffer();})
              .then(function(buf){window.__logZipB64=b64(buf);window.__logDone={status:'ready',zipBytes:buf.byteLength};});
          } else if(typeof s.data==='string'){ window.__logDone={status:'code'+s.data}; }
          else if(tries<20){ setTimeout(poll,1500); } else { window.__logDone={status:'timeout'}; }
        }); })();
    });
  return 'started';
})();"
# 等 ~5s 后取 window.__logDone 确认 ready，再取 window.__logZipB64
```
宿主机解码：`browser-act eval "window.__logZipB64"` → 存 `.b64` → `base64 -D < log.b64 > log.zip`（**macOS 用 `-D` 不是 `-d`**）→ `unzip` → `iconv -f GBK -t UTF-8 <解压后的.txt> > log.txt`。最终产物文件名固定为 `log.txt`（不要 `log_utf8.txt`）。

### Step 7: 转换为 CSV 并保存

用 Python 将 JSON 转为 UTF-8 CSV：

```python
import json, csv

# 交易详情
with open('transactions_raw.json') as f:
    data = json.load(f)
txns = data['data']['transaction']
with open('transactions.csv', 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f)
    w.writerow(['日期','委托时间','标的','交易类型','下单类型','成交数量','成交价','成交额','平仓盈亏','手续费'])
    for t in txns:
        w.writerow([t['date'], t['time'], t['stock'], t['transaction'], t['type'],
                     t['amount'], t['price'], t['total'], t['gains'], t['commission']])

# 持仓数据
with open('positions_raw.json') as f:
    data = json.load(f)
positions = data['data']['position']
with open('positions.csv', 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f)
    w.writerow(['日期','品种','标的','多空','数量','可用数量','收盘价','市值','盈亏','开仓均价','当日盈亏'])
    for p in positions:
        w.writerow([p.get('date',''), p.get('security',''), p.get('stock',''),
                     p.get('side',''), p.get('amount',''), p.get('closeableAmount',''),
                     p.get('price',''), p.get('value',''), p.get('gain',''),
                     p.get('avgCost',''), p.get('dailyGains','')])
```

---

