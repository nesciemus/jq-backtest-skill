# -*- coding: utf-8 -*-
"""
jq_verify.py - 聚宽回测全流程封装 (skill 权威版)
=====================================================================
位置: ~/.claude/skills/jq-backtest/jq_verify.py
封装 skills/jq-backtest/SKILL.md Part2 的 browser-act 自动化:
  browser open 策略列表 → (新建/复用策略) → eval 注入策略代码
  → eval React setter 设回测日期 → 命名策略 → click 运行 → 拿 backtestId
  → 轮询 total_returns 非 '--' → fetch 5 数据源
  → 解码写 jq_exports/<backtestId>_<desc>/ 7 件套 → 记 credit
**内化的规范 (无需调用方再记, 见 SKILL.md「策略命名规范」/ 踩坑#14/#21)**:
  1. 默认命名: --name 未传 → 自动用策略脚本名去 .py (Path.stem) 命名。
     杜绝聚宽默认名"这是一个简单的策略-N", 实现 local→jq 命名一致。
  2. 就地改 (--reuse <algorithmId>): 调试同一策略 bug → 打开该 algorithmId 的
     edit 页覆盖代码重跑, 不新建策略 (踩坑#14)。版本迭代 (v1→v2) 才新建 + bump 版本号。

设计要点 (务必读):
  1. 本模块只做 session 级操作 (open/click/input/eval/state).
     **不碰 browser create/delete** —— 那是 browser-act 的 HARD BLOCK
     (见 `get-skills advanced`, 必须用户确认). browser 由人工一次性创建
     (chrome 类型, --headed 弹窗手动登录聚宽; 不 --source-profile, 聚宽 session-only
     cookie reimport 会被判异常重登), 之后 jq_verify 复用其 session.
  2. 聚宽是 React 页面, 日期输入框直接 input 不触发状态更新 → 用 eval 模拟
     React setter (SKILL.md Step4). 策略代码注入用 eval window.editor.setValue.
  3. fetch 4 个导出按钮全走 window.location.href, browser-act 接不住下载 →
     一律用 eval + fetch + base64 回传 stdout, 宿主机解码 (SKILL.md Step6).
  4. selector 部分按钮用 state 文本匹配动态定位 (聚宽改版时只改常量/匹配词).
  5. 失败 dump DOM markdown + 截图到 debug/ 便于排查.
  6. metrics.json 只存聚宽原始 DOM 指标; 盈亏比换算/alpha 判定留给上层对账.
     本地口径 (CleanBacktest) 永远不在这里对账.

前置条件:
  - browser-act 已装 (uv tool install browser-act-cli --python 3.12)
  - 存在一个 chrome 类型 browser, 已导入聚宽登录态:
      browser-act browser list          # 拿 ID
  - 聚宽已登录有效 (登录态过期则需人工重新导入 profile)

路径 (环境变量可覆盖; 默认 credit/quota/debug 随 skill 全局, jq_exports 随 cwd 项目级):
  JQ_EXPORTS_DIR  导出产物目录    默认 <cwd>/jq_exports
  JQ_CREDIT_FILE  额度记账文件    默认 <skill_dir>/jq_credit.json (全局, 跨项目共享聚宽账户额度)
  JQ_QUOTA_FILE   额度配置文件    默认 <skill_dir>/jq_quota.json
  JQ_DEBUG_DIR    失败 dump 目录  默认 <skill_dir>/debug

用法 (CLI, 一键回测):
  python ~/.claude/skills/jq-backtest/jq_verify.py \\
      --strategy examples/dual_ma_etf.py \\
      --start 2025-01-01 --end 2026-06-15 \\
      --browser-id <chrome-browser-id> --desc 首次端到端验证
  # 默认 --name=脚本名(dual_ma_etf); 调试改 bug 加 --reuse <algorithmId> 就地改

用法 (库, 需 sys.path 含 skill 目录):
  from jq_verify import run_jq_backtest
  result = run_jq_backtest(strategy_code=code, start='2025-01-01',
                           end='2026-06-15', browser_id='<id>', desc='...',
                           name='my_strategy', reuse=None)
"""
import os
import re
import sys
import time
import json
import base64
import zipfile
import argparse
import subprocess
from pathlib import Path

SKILL_DIR = os.path.dirname(os.path.abspath(__file__))
JQ_EXPORTS = os.environ.get('JQ_EXPORTS_DIR', os.path.join(os.getcwd(), 'jq_exports'))
DEBUG_DIR = os.environ.get('JQ_DEBUG_DIR', os.path.join(SKILL_DIR, 'debug'))
CREDIT_FILE = os.environ.get('JQ_CREDIT_FILE', os.path.join(SKILL_DIR, 'jq_credit.json'))
QUOTA_FILE = os.environ.get('JQ_QUOTA_FILE', os.path.join(SKILL_DIR, 'jq_quota.json'))

# 额度护栏来自 jq_quota.json (插件式 tier 配置; 升 SVIP 改 tier 一行)
# 聚宽 VIP: 180 CPU 分钟/天, 无每日回测次数上限 (runs_cap=null); 导出明细各免费 10 次/天
# used_min 是 jq_verify 实测全流程墙钟 (含 browser 操作, 偏保守)
_DEFAULT_QUOTA_PLAN = {'daily_minutes_cap': 160, 'daily_runs_cap': None}

# 聚宽 URL
URL_STRATEGY_LIST = 'https://www.joinquant.com/algorithm/index/list'


class JqVerifyError(Exception):
    """聚宽回测流程错误."""


# ============================================================
# browser-act CLI 底层封装
# ============================================================

# browser-act 0.1.27 CDP 瞬态连接错误特征 — jq_verify 长流程连续多次 browser-act
# 调用, 单次瞬态不该让整个回测失败 (实证: open_strategy_list 'no close frame' /
# fetch_metrics_dom 'frame tree could not be built'). 仅这些 rc!=0 瞬态才重试,
# 真实错误 (选择器/JS 异常, 消息不同) 不被掩盖.
_CDP_TRANSIENT = (
    'no close frame',
    'frame tree could not be built',
    'target closed',
    'target detached',
    'connection reset',
    'session closed',
    'protocol error',
)


def _run(args, session='jq', timeout=60, retries=3):
    """执行 browser-act 命令, 返回 (rc, stdout, stderr).

    CDP 瞬态错误自动重试 (backoff 2s/4s): browser-act 0.1.27 navigate 后立即
    eval 偶发 frame-tree 未建好 / WebSocket 关闭握手失败, 重试一次通常自愈.
    仅 rc!=0 且 stderr 含 _CDP_TRANSIENT 特征才重试, 避免掩盖真实错误.
    """
    cmd = ['browser-act']
    if session:
        cmd += ['--session', session]
    cmd += [str(a) for a in args]
    last = None
    for attempt in range(retries):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise JqVerifyError('timeout (%ds): %s' % (timeout, ' '.join(cmd)))
        except FileNotFoundError:
            raise JqVerifyError('browser-act 未安装: uv tool install browser-act-cli --python 3.12')
        last = r
        err = (r.stderr or '').lower()
        if (r.returncode != 0 and any(k in err for k in _CDP_TRANSIENT)
                and attempt < retries - 1):
            time.sleep(2 * (attempt + 1))
            continue
        return r.returncode, r.stdout, r.stderr
    return last.returncode, last.stdout, last.stderr


def _eval(js, session='jq', timeout=90):
    """执行 JS, 返回 stdout (strip). rc!=0 或 stderr 有错 raise."""
    rc, out, err = _run(['eval', js], session, timeout)
    if rc != 0:
        raise JqVerifyError('eval failed (rc=%d): %s' % (rc, (err or '')[:300]))
    return out.strip()


def _click(idx, session='jq'):
    rc, _, err = _run(['click', str(idx)], session)
    if rc != 0:
        raise JqVerifyError('click %s failed: %s' % (idx, (err or '')[:300]))


def _wait_stable(session='jq', timeout_ms=60000):
    _run(['wait', 'stable', '--timeout', str(timeout_ms)], session,
         timeout=timeout_ms // 1000 + 30)


def _state(session='jq'):
    rc, out, err = _run(['state'], session)
    if rc != 0:
        raise JqVerifyError('state failed: %s' % (err or '')[:300])
    return out


def _find_index(keyword, session='jq', exclude=None):
    """从 state 输出按文本子串匹配元素 INDEX.

    state 输出形如: [1] <a /> Learn more, [2] input "Search", [3] button "Go"
    聚宽改版/多语言时改这里 (或改 keyword 常量).
    """
    out = _state(session)
    for line in out.splitlines():
        m = re.match(r'\s*\[(\d+)\]', line)
        if not m:
            continue
        if exclude and exclude in line:
            continue
        if keyword in line:
            return m.group(1)
    return None


def _dump_debug(label, session='jq'):
    """失败时 dump DOM markdown + 截图到 debug/."""
    os.makedirs(DEBUG_DIR, exist_ok=True)
    ts = time.strftime('%Y%m%d_%H%M%S')
    base = os.path.join(DEBUG_DIR, '%s_%s' % (label, ts))
    try:
        rc, md, _ = _run(['get', 'markdown'], session)
        with open(base + '.md', 'w', encoding='utf-8') as f:
            f.write((md or '')[:80000])
    except Exception:
        pass
    try:
        _run(['screenshot', base + '.png'], session)
    except Exception:
        pass


# ============================================================
# browser → ID 解析
# ============================================================

def resolve_browser_id(name_or_id, timeout=30):
    """把 browser name 解析成 browser-act 认的 ID.

    browser-act `browser open` 按 ID 查找, 不认 name (实测 0.1.27:
    name="jq-backtest" 直接 open 报 not_found). 这里从 `browser list`
    解析 id↔name: 传入已是 ID → 原样返回; 传入是 name → 返回对应 ID.
    """
    rc, out, err = _run(['browser', 'list'], session=None, timeout=timeout)
    if rc != 0:
        raise JqVerifyError('browser list 失败 (rc=%d): %s' % (rc, (err or '')[:200]))
    ids, names = [], []
    for ln in (out or '').splitlines():
        mid = re.search(r'id=(\S+)', ln)
        mname = re.search(r'name="([^"]*)"', ln)
        if mid:
            ids.append(mid.group(1))
            names.append(mname.group(1) if mname else '')
    # 1) 已是 ID → 直返
    if name_or_id in ids:
        return name_or_id
    # 2) 是 name → 返回对应 ID
    for i, nm in enumerate(names):
        if nm and nm == name_or_id:
            return ids[i]
    raise JqVerifyError(
        'browser 未找到: "%s". 现有: %s' % (
            name_or_id, ', '.join('%s="%s"' % (i, n) for i, n in zip(ids, names)) or '无'))


# ============================================================
# 聚宽页面流程
# ============================================================

def open_strategy_list(browser_id, session='jq'):
    """打开聚宽策略列表页."""
    rc, _, err = _run(['browser', 'open', browser_id, URL_STRATEGY_LIST], session)
    if rc != 0:
        raise JqVerifyError('open strategy list failed: %s' % (err or '')[:300])
    _wait_stable(session)


def click_new_strategy(browser_id, session='jq', initial_capital=1000000):
    """进入'股票策略'编辑器 (加载 window.editor + startTime/endTime).

    聚宽'新建策略'是下拉触发器——点它只展开'股票策略/期货策略/...'下拉菜单,
    window.editor 不加载 (bug-053: dump 实证). 直接 browser open 股票策略编辑器
    URL 最稳: 独立验证已确认 open 后 OK_EDITOR + HAS_DATE_INPUTS.
    baseCapital 设初始资金 (run_jq_backtest 无独立 set_capital, 初始资金只靠此 URL;
    默认 100万).
    """
    url = ('https://www.joinquant.com/algorithm/index/new'
           '?restore=0&type=stock&baseCapital=%d') % int(initial_capital)
    rc, _, err = _run(['browser', 'open', browser_id, url], session)
    if rc != 0:
        raise JqVerifyError('进入股票策略编辑器失败 (browser open): %s' % (err or '')[:300])
    _wait_stable(session)
    return 'editor'


def open_existing_strategy(browser_id, algorithm_id, session='jq', initial_capital=1000000):
    """打开【已有】策略 edit 页就地改代码 (踩坑#14: 调试同一策略 bug 不新建策略).

    聚宽 edit 页 URL: /algorithm/index/edit?algorithmId=<id>. 打开后 window.editor
    加载该策略现有代码, inject_code 覆盖之. 命名时同名即可 (调试不改版本号).
    版本迭代 (v1->v2) 不要用本函数 -- 那应新建策略 + bump _vN (见 SKILL.md「策略命名规范」).

    baseCapital 经 URL 传初始资金 (聚宽 edit 页也认这个参数).
    """
    url = ('https://www.joinquant.com/algorithm/index/edit?algorithmId=%s'
           '&baseCapital=%d') % (algorithm_id, int(initial_capital))
    rc, _, err = _run(['browser', 'open', browser_id, url], session)
    if rc != 0:
        raise JqVerifyError('打开已有策略 edit 页失败 (algorithmId=%s): %s' % (
            algorithm_id, (err or '')[:300]))
    _wait_stable(session)
    return 'editor'


def inject_code(code, session='jq'):
    """eval 注入策略代码到聚宽编辑器 (base64 避转义, utf-8 安全).

    双写 + 校验: window.editor.setValue(可视化 Monaco/Ace) + #code textarea.value(表单字段).
    踩坑(2026-07-23 实测坐实): handleBuildBacktest 序列化的是【表单 #code textarea】,
    不是 window.editor; setValue 只改编辑器显示,【不同步 #code】→ 表单提交的是页面加载时
    #code 的旧值(新策略=默认平安银行 000001 模板), 回测跑错策略.
    实证: editor=新策略代码 但 #code 仍=平安银行模板 → 跑了平安银行.
    修: 显式 React setter 写 #code.value + dispatch input/change 触发同步, 再校验长度对齐, 不对齐直接 raise.
    """
    b64 = base64.b64encode(code.encode('utf-8')).decode('ascii')
    # atob→binary string→escape/decodeURI 还原 utf-8 (避免中文乱码)
    js = (
        '(function(){'
        'var code=decodeURIComponent(escape(atob("%s")));'
        'if(!window.editor)return "NO_EDITOR";'
        'window.editor.setValue(code);'
        'var ce=document.getElementById("code");'
        'if(!ce)return "NO_CODE_FIELD";'
        'var setter=(Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype,"value")||{}).set'
        '||(Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,"value")||{}).set;'
        'if(setter){setter.call(ce,code);}else{ce.value=code;}'
        'ce.dispatchEvent(new Event("input",{bubbles:true}));'
        'ce.dispatchEvent(new Event("change",{bubbles:true}));'
        'return "OK:want="+code.length+"|ed="+window.editor.getValue().length+"|code="+ce.value.length;'
        '})();'
    ) % b64
    res = _eval(js, session)
    # NO_EDITOR: click_new_strategy 后 Monaco 编辑器异步加载, _wait_stable 只等 DOM 不等 Monaco;
    # 轮询等待 (不 kill 实例保登录态, 见 SKILL.md browser 类型铁律).
    _ed_wait = 0
    while res == 'NO_EDITOR' and _ed_wait < 6:
        time.sleep(2)
        _ed_wait += 1
        res = _eval(js, session)
    if not res.startswith('OK'):
        _dump_debug('inject_fail', session)
        raise JqVerifyError('inject_code 失败 (%s, 等 %d 次 Monaco 仍 NO_EDITOR): 编辑器/#code 未就绪, dump 已存' % (res, _ed_wait))
    # 校验 #code 真同步 (setValue 不同步 #code 是已知坑, 见 docstring; 不校验会静默跑错策略)
    m = re.search(r'want=(\d+)\|ed=(\d+)\|code=(\d+)', res)
    want, code_len = (m.group(1), m.group(3)) if m else ('?', '?')
    if not m or int(code_len) != int(want):
        _dump_debug('code_not_synced', session)
        raise JqVerifyError('inject_code: #code textarea 未同步 (want=%s code=%s) — '
                            '表单会提交旧代码跑错策略, dump 已存' % (want, code_len))
    return res


def _norm_date(s):
    """归一化日期为 YYYY-MM-DD. 聚宽后端要求带横杠; 无横杠 '20220101' 会解析失败 fallback 今天,
    报'结束时间大于前一交易日'. 接受: '20220101' / '2022-01-01' / '20220101 00:00:00' / '2022-01-01 00:00:00'."""
    d = str(s).strip().split(' ')[0].split('T')[0]
    if '-' in d:
        p = d.split('-')
        if len(p) == 3:
            return '%s-%s-%s' % (p[0], p[1].zfill(2), p[2].zfill(2))
    if len(d) == 8 and d.isdigit():
        return '%s-%s-%s' % (d[:4], d[4:6], d[6:8])
    return d


def set_dates(start, end, session='jq'):
    """React date picker: 用原生 setter 触发状态更新 (直接 input 无效, SKILL.md Step4).
    日期经 _norm_date 归一化为 YYYY-MM-DD (聚宽后端要带横杠; 无横杠会 fallback 今天)."""
    s_norm, e_norm = _norm_date(start), _norm_date(end)
    js = (
        '(function(){'
        'var setter=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,"value").set;'
        'var si=document.getElementById("startTime"),ei=document.getElementById("endTime");'
        'if(!si||!ei)return "NO_DATE_INPUT";'
        'setter.call(si,"%s 00:00:00");si.dispatchEvent(new Event("input",{bubbles:true}));'
        'si.dispatchEvent(new Event("change",{bubbles:true}));'
        'setter.call(ei,"%s 23:59:59");ei.dispatchEvent(new Event("input",{bubbles:true}));'
        'ei.dispatchEvent(new Event("change",{bubbles:true}));'
        'return "OK:"+si.value+"|"+ei.value;'
        '})();'
    ) % (s_norm, e_norm)
    res = _eval(js, session)
    if not res.startswith('OK'):
        _dump_debug('no_date_input', session)
        raise JqVerifyError('set_dates: 日期输入框未找到 (startTime/endTime id 改版?)')
    return res


def set_strategy_name(name, session='jq'):
    """给策略命名 (SKILL.md 命名规范). 改【策略名】(algorithmId 绑定, 策略列表可见)。
    **须在 click_run 前、于 edit 页调** (click_new_strategy 后已在 edit 页, 不用导航):
    点 .algo-title(h2) 显 <input id=title-box name=algorithm[name]> → React setter 设值
    + blur 自动保存 (实证 2026-06-30 重载持久化)。

    ⚠️ 顺序铁律: 必须在 click_run **前**调。回测名(backtestId 绑定)≠策略名(独立),
    但提交回测时回测名默认继承当前策略名 → 先命名后运行, 回测名才对; 先运行后命名,
    回测名留默认"这是一个简单的策略-N"(错)。旧版先运行后命名 + 点 .icon_edit 改回测名,
    现统一为 edit 页先命名策略名, 回测名继承。非致命: 失败 warn+dump 不阻断回测。
    """
    safe = name.replace('\\', '\\\\').replace('"', '\\"')
    # 1. 点 .algo-title(h2) 显 #title-box input (须在 edit 页)
    r0 = _eval('(function(){var a=document.querySelector(".algo-title");if(a){a.click();return "OK";}return "NONE";})()', session)
    if r0 != 'OK':
        _dump_debug('no_name_input', session)
        sys.stderr.write('[jq_verify] WARN 策略命名失败 (无 .algo-title, 可能不在 edit 页; dump 已存): %s\n' % name)
        return r0
    _wait_stable(session)
    # 2. 设 #title-box (React setter) + blur 自动保存
    js = ('(function(){var el=document.getElementById("title-box");'
          'if(!el||el.offsetParent===null)return "NO_INPUT";'
          'var setter=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,"value").set;'
          'setter.call(el,"__N__");'
          'el.dispatchEvent(new Event("input",{bubbles:true}));'
          'el.dispatchEvent(new Event("change",{bubbles:true}));'
          'el.blur&&el.blur();return "SET:"+el.value;})()').replace('__N__', safe)
    res = _eval(js, session)
    if res.startswith('SET'):
        sys.stderr.write('[jq_verify] 策略命名(策略名/algorithmId, click_run 前): %s\n' % name)
        return res
    _dump_debug('no_name_input', session)
    sys.stderr.write('[jq_verify] WARN 策略命名失败 (%s; dump 已存): %s\n' % (res, name))
    return res


def click_run(session='jq'):
    """提交【运行回测/full_backtest】(SKILL.md Step5). 绝不直接 handleBuildBacktest(=编译运行).

    运行回测入口 = window.newHuice() (daily-new-backtest-button 的 click handler,
    data-intro="点击\"运行回测\"进行完整的回测"). newHuice 内部: $("#type").val(0)
    + 同步 #code + checkBacktestNoLonger(额度) + handleBuildBacktest(form, cb).
    【type=0 是 full_backtest 的关键】—— 直接 handleBuildBacktest 不设 type=0
    → simple_backtest = 编译运行(只出6指标, 无交易/持仓, 旧条目无法回查).

    2026-08-13 坐实: 旧 click_run 直接 handleBuildBacktest → 虽产生 backtestId 跳 detail,
    但聚宽标"编译运行"(detail runTexts=["编译运行"], 实测坐实).
    根因 = 缺 $("#type").val(0). 改走 newHuice() 让聚宽自己设 type=0 + 完整流程.
    """
    js = ('(function(){'
          'if(typeof window.newHuice!=="function")return "NO_HUICE";'
          'if(typeof disableNewBacktestBtn!=="undefined"&&disableNewBacktestBtn){'
          'disableNewBacktestBtn=!1;'
          '}'
          'try{window.newHuice();return "OK";}'
          'catch(e){return "ERR:"+e;}'
          '})();')
    res = _eval(js, session)
    if res.startswith('OK'):
        sys.stderr.write('[jq_verify] click_run: newHuice() 已提交 (运行回测/full_backtest, type=0), 等跳转详情页\n')
        return res
    _dump_debug('run_fail_%s' % res, session)
    raise JqVerifyError('click_run: 运行回测提交失败 (%s). newHuice()=运行回测入口(设 type=0); '
                        '绝不直接 handleBuildBacktest(无 type=0 = 编译运行).' % res)


def get_backtest_id(session='jq', timeout=60):
    """运行后等页面跳转, 从 URL 取 backtestId (唯一权威 id, 见踩坑#5; 全局变量 backtestId
    多次提交后会脏不可信). URL 无则 fallback window.__jqBtid (click_run 的 cb 存的备份)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        res = _eval(
            '(function(){'
            'var m=(location.href.match(/backtestId=([a-f0-9]+)/)||[])[1];'
            'if(m)return "URL:"+m;'
            'if(window.__jqBtid)return "CB:"+window.__jqBtid;'
            'return "NONE";'
            '})()', session)
        if res.startswith('URL:') or res.startswith('CB:'):
            return res.split(':', 1)[1]
        time.sleep(2)
    _dump_debug('no_btid', session)
    raise JqVerifyError('get_backtest_id: 跳转超时, URL 无 backtestId (handleBuildBacktest 未跳转? dump 已存)')


def poll_result(session='jq', timeout=900, interval=15):
    """轮询 total_returns 非 '--'. 返回 {status, total_returns?}.

    status: COMPLETED / FAILED / TIMEOUT
    """
    deadline = time.time() + timeout
    js = (
        '(function(){'
        'var body=document.body.innerText||"";'
        'if(body.indexOf("回测失败")!==-1)return "FAILED";'
        'var v=document.getElementById("total_returns");'
        'var t=v?v.textContent.trim():"";'
        'if(t&&t!=="--")return "COMPLETED:"+t;'
        'return "RUNNING";'
        '})();'
    )
    while time.time() < deadline:
        res = _eval(js, session)
        if res.startswith('COMPLETED'):
            return {'status': 'COMPLETED', 'total_returns': res.split(':', 1)[1]}
        if res == 'FAILED':
            _dump_debug('backtest_failed', session)
            return {'status': 'FAILED'}
        time.sleep(interval)
    _dump_debug('poll_timeout', session)
    return {'status': 'TIMEOUT'}


def open_result_page(browser_id, btid, session='jq'):
    """open 回测结果 detail 页并等稳定.

    聚宽回测完成后结果页会自动跳回策略列表页 (bug-054: poll 拿到 total_returns
    后页面随即卸载, fetch_metrics_dom 读到空 {}). 主动 browser open detail URL 锁定
    结果页, 才能读 21 个 stat-value 指标 + 3 个 export 按钮.
    """
    url = 'https://www.joinquant.com/algorithm/backtest/detail?backtestId=%s' % btid
    rc, _, err = _run(['browser', 'open', browser_id, url], session)
    if rc != 0:
        raise JqVerifyError('open 结果页失败: %s' % (err or '')[:300])
    _wait_stable(session)


# ============================================================
# 数据抓取 (5 源)
# ============================================================

def fetch_metrics_dom(session='jq', timeout=30):
    """DOM 提取所有 stat-value 指标 → dict (原始值, 不换算).

    轮询等 total_returns 非 '--' (页面渲染完成): open_result_page 重新 open detail
    后 stat-value 初始是 '--' 占位, wait_stable 在占位态就返回 (bug-056), 须主动
    轮询等指标渲染出真值再抓.
    """
    js = (
        '(function(){var r={};'
        'document.querySelectorAll("div.stat-value").forEach(function(e){'
        'if(e.id)r[e.id]=e.textContent.trim();});'
        'return JSON.stringify(r);})();'
    )
    deadline = time.time() + timeout
    r = {}
    while time.time() < deadline:
        r = json.loads(_eval(js, session))
        tr = r.get('total_returns', '')
        if tr and tr != '--':
            return r
        time.sleep(1)
    return r  # 超时返回最后抓到的 (可能全 '--')


def fetch_result_csv(session, btid, out_path):
    """收益概述 CSV (GBK): fetch arrayBuffer→base64→回传→解码 utf-8."""
    js = (
        '(function(){'
        'return fetch("/algorithm/backtest/export?backtestId=%s&type=result",{credentials:"include"})'
        '.then(function(r){return r.arrayBuffer();})'
        '.then(function(buf){var b=new Uint8Array(buf),s="",i=0;'
        'while(i<b.length){s+=String.fromCharCode.apply(null,b.subarray(i,i+8192));i+=8192;}'
        'window.__csvB64=btoa(s);return "OK:"+buf.byteLength;});})();'
    ) % btid
    res = _eval(js, session, timeout=120)
    if not res.startswith('OK'):
        raise JqVerifyError('fetch_result_csv failed: %s' % res)
    b64 = _eval('window.__csvB64', session, timeout=90)
    raw = base64.b64decode(b64)
    try:
        text = raw.decode('gbk')
    except Exception:
        text = raw.decode('utf-8', errors='replace')
    with open(out_path, 'w', encoding='utf-8') as f:
        f.write(text)


def fetch_json_api(session, btid_btn, kind):
    """交易详情/持仓 JSON. kind='transactionInfo'|'positionInfo'.

    btid_btn = 导出按钮上的 backtestid 属性 (≠ 全局 backtestId).
    必须带 &limit=50000 否则截断 (SKILL.md Step6c).
    """
    js = (
        '(function(){'
        'return fetch("/algorithm/backtest/%s?backtestId=%s&ajax=1&limit=50000",{credentials:"include"})'
        '.then(function(r){return r.text();});})();'
    ) % (kind, btid_btn)
    txt = _eval(js, session, timeout=120)
    obj = json.loads(txt)
    # data.max===false 表示数据被截断, 警告但不中断
    if isinstance(obj.get('data'), dict) and obj['data'].get('max') is False:
        sys.stderr.write('⚠️ %s 返回 max=false (数据可能截断), 考虑加大 limit\n' % kind)
    return obj


def fetch_log_zip(session, btid_log, token, out_dir):
    """日志异步打包: addExportZip→轮询 getExportStatus('1')→getExportZip.

    解压 → GBK→utf-8 → log.txt.
    """
    js_start = (
        '(function(){window.__logDone=null;'
        'fetch("/algorithm/backtest/addExportZip?ajax=1&token=%s&backtestId=%s&type=log&useCredit=0",{credentials:"include"})'
        '.then(function(r){return r.json();}).then(function(res){'
        'var task=res.data,tries=0;'
        '(function poll(){'
        'fetch("/algorithm/backtest/getExportStatus?ajax=1&token=%s&task="+task,{credentials:"include"})'
        '.then(function(r){return r.json();}).then(function(s){tries++;'
        'if(typeof s.data==="string"&&parseInt(s.data)===1){'
        'fetch("/algorithm/backtest/getExportZip?task="+task,{credentials:"include"})'
        '.then(function(r){return r.arrayBuffer();}).then(function(buf){'
        'var b=new Uint8Array(buf),str="",i=0;'
        'while(i<b.length){str+=String.fromCharCode.apply(null,b.subarray(i,i+8192));i+=8192;}'
        'window.__logZipB64=btoa(str);window.__logDone={status:"ready",n:buf.byteLength};});}'
        'else if(typeof s.data==="string"){window.__logDone={status:"code"+s.data};}'
        'else if(tries<25){setTimeout(poll,1500);}else{window.__logDone={status:"timeout"};}'
        '});})();});return "started";})();'
    ) % (token, btid_log, token)
    _eval(js_start, session)
    # 轮询打包完成 (最长 ~90s)
    deadline = time.time() + 90
    while time.time() < deadline:
        d = _eval('window.__logDone?JSON.stringify(window.__logDone):"WAIT"', session)
        if d != 'WAIT':
            obj = json.loads(d)
            if obj.get('status') != 'ready':
                raise JqVerifyError('fetch_log_zip 打包失败: %s' % obj.get('status'))
            break
        time.sleep(3)
    else:
        raise JqVerifyError('fetch_log_zip 打包超时 (90s)')
    b64 = _eval('window.__logZipB64', session, timeout=90)
    zip_path = os.path.join(out_dir, 'log.zip')
    with open(zip_path, 'wb') as f:
        f.write(base64.b64decode(b64))
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        raw = z.read(names[0])
    try:
        text = raw.decode('gbk')
    except Exception:
        text = raw.decode('utf-8', errors='replace')
    with open(os.path.join(out_dir, 'log.txt'), 'w', encoding='utf-8') as f:
        f.write(text)


# ============================================================
# JSON → CSV 转换 (SKILL.md Step7)
# ============================================================

def _txn_to_csv(txn_obj, out_path):
    rows = txn_obj.get('data', {}).get('transaction', [])
    import csv
    with open(out_path, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['日期', '委托时间', '标的', '交易类型', '下单类型',
                    '成交数量', '成交价', '成交额', '平仓盈亏', '手续费'])
        for t in rows:
            w.writerow([t.get('date', ''), t.get('time', ''), t.get('stock', ''),
                        t.get('transaction', ''), t.get('type', ''),
                        t.get('amount', ''), t.get('price', ''), t.get('total', ''),
                        t.get('gains', ''), t.get('commission', '')])


def _pos_to_csv(pos_obj, out_path):
    rows = pos_obj.get('data', {}).get('position', [])
    import csv
    with open(out_path, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['日期', '品种', '标的', '多空', '数量', '可用数量',
                    '收盘价', '市值', '盈亏', '开仓均价', '当日盈亏'])
        for p in rows:
            w.writerow([p.get('date', ''), p.get('security', ''), p.get('stock', ''),
                        p.get('side', ''), p.get('amount', ''), p.get('closeableAmount', ''),
                        p.get('price', ''), p.get('value', ''), p.get('gain', ''),
                        p.get('avgCost', ''), p.get('dailyGains', '')])


# ============================================================
# 额度记账 (双护栏: 次数 + 分钟, 日切重置)
# ============================================================

def _load_credit():
    if os.path.exists(CREDIT_FILE):
        try:
            with open(CREDIT_FILE) as f:
                return json.load(f)
        except Exception:
            pass
    return {'reset_date': time.strftime('%Y-%m-%d'),
            'runs_today': 0, 'used_min': 0, 'history': []}


def _save_credit(c):
    with open(CREDIT_FILE, 'w', encoding='utf-8') as f:
        json.dump(c, f, ensure_ascii=False, indent=2)


def _load_quota():
    """读 jq_quota.json 当前 tier 的 plan. 失败 fallback 默认 (VIP 保守)."""
    try:
        with open(QUOTA_FILE) as f:
            q = json.load(f)
        plan = q.get('plans', {}).get(q.get('tier', 'vip'), _DEFAULT_QUOTA_PLAN)
        return {
            'daily_minutes_cap': plan.get('daily_minutes_cap', _DEFAULT_QUOTA_PLAN['daily_minutes_cap']),
            'daily_runs_cap': plan.get('daily_runs_cap'),  # None=不限次数
            'tier': q.get('tier', 'vip'),
        }
    except Exception:
        return dict(_DEFAULT_QUOTA_PLAN, tier='vip')


def _reset_if_new_day(c):
    today = time.strftime('%Y-%m-%d')
    if c.get('reset_date') != today:
        c['reset_date'] = today
        c['runs_today'] = 0
        c['used_min'] = 0


def check_credit():
    """检查额度 (日切重置). 返回 (ok, credit_dict 或 reason_str).

    护栏来自 jq_quota.json 当前 tier:
      - minutes_cap: 实测墙钟累计上限 (真瓶颈, 聚宽 VIP 180 CPU 分钟/天)
      - runs_cap: null=不限次数 (聚宽 VIP 无次数上限); 非 null 时作额外软保险
    """
    c = _load_credit()
    _reset_if_new_day(c)
    _save_credit(c)
    quota = _load_quota()
    runs_cap = quota['daily_runs_cap']
    if runs_cap is not None and c.get('runs_today', 0) >= runs_cap:
        return False, 'runs_today=%d >= cap %d' % (c['runs_today'], runs_cap)
    if c.get('used_min', 0) >= quota['daily_minutes_cap']:
        return False, 'used_min=%d >= cap %d (tier=%s)' % (c['used_min'], quota['daily_minutes_cap'], quota['tier'])
    return True, c


def _spend_credit(minutes):
    c = _load_credit()
    _reset_if_new_day(c)
    c['runs_today'] = c.get('runs_today', 0) + 1
    c['used_min'] = c.get('used_min', 0) + minutes
    c.setdefault('history', []).append({
        'date': time.strftime('%Y-%m-%d %H:%M:%S'), 'minutes': minutes,
        'runs_today': c['runs_today'], 'used_min': c['used_min']})
    _save_credit(c)


# ============================================================
# 主流程
# ============================================================

def submit_backtest(strategy_code, start, end, browser_id,
                    initial_capital=1e6, session='jq',
                    skip_credit=False, auto_new=True, name=None, reuse=None):
    """提交聚宽回测, 拿到 backtestId 即返回 (不等跑完).

    submit/check 拆分 (贴合聚宽 submit→backtestId→查 异步本性):
      本函数只做 submit: credit-闸 (只查不 spend) → resolve_browser_id →
      open_strategy_list → (reuse? open_existing_strategy : click_new_strategy) →
      inject_code → set_dates → set_strategy_name → click_run → get_backtest_id.
    reuse vs auto_new (踩坑#14 就地改规范, 见 SKILL.md):
      - reuse=<algorithmId>  打开已有策略 edit 页覆盖代码重跑 (调试 bug, 不污染策略列表)
      - reuse=None + auto_new=True   新建策略 (默认; 版本迭代 v1→v2 用此 + bump name 版本号)
      - reuse=None + auto_new=False  假定已在编辑器 (调试用)
      reuse 优先于 auto_new.
    name (命名规范, SKILL.md「策略命名规范」): 须在 click_run 前命名 → 回测名继承策略名.
      CLI main() 已默认 name=脚本名去.py; 库调用方应自传.

    返回: btid (32 位 hex). 抛 JqVerifyError 表示提交失败 (额度不足/browser 缺/页面异常).
    """
    # 1. 额度检查 (只查; spend 在 check 完成时按全墙钟计, 避免半途崩了还记账)
    if not skip_credit:
        ok, info = check_credit()
        if not ok:
            raise JqVerifyError('聚宽额度不足: %s' % info)
    sys.stderr.write('[jq_verify] submit 回测 %s ~ %s\n' % (start, end))

    # 1b. browser name → ID (browser-act open 认 ID 不认 name, bug-057)
    browser_id = resolve_browser_id(browser_id)

    # 2. 打开策略列表
    open_strategy_list(browser_id, session)

    # 3. 进入编辑器: reuse 就地改 (踩坑#14) / 否则新建
    if reuse:
        open_existing_strategy(browser_id, reuse, session, initial_capital)
    elif auto_new:
        click_new_strategy(browser_id, session, initial_capital)

    # 4. 注入代码
    inject_code(strategy_code, session)
    _wait_stable(session)

    # 5. 设日期
    set_dates(start, end, session)

    # 5b. 命名策略 (须在 click_run 前: 回测提交时回测名继承策略名, 否则回测名留默认)
    if name:
        set_strategy_name(name, session)

    # 6. 运行 (完整回测, 非编译运行)
    click_run(session)

    # 7. 拿 backtestId (全局变量, CSV 导出用) — submit 边界: 到此为止
    btid = get_backtest_id(session)
    sys.stderr.write('[jq_verify] backtestId=%s\n' % btid)
    return btid


def check_backtest(btid, browser_id, desc='', session='jq',
                   poll_timeout=900, poll_interval=15,
                   strategy_code=None, skip_credit=False, t0=None):
    """等回测跑完 + 抓 7 件套到 jq_exports/<btid>_<desc>/. 返回 result dict.

    配合 submit_backtest: btid 来自 submit; browser_id 可 name 或 ID (内部
    resolve_browser_id 幂等解析, 故 v2 跨进程 check 也能自解析).

    参数:
      btid           submit_backtest 返回的 backtestId
      browser_id     chrome browser 的 ID 或 name
      desc           输出目录后缀 (jq_exports/<btid>_<desc>/), 空则只用 btid
      session        browser-act session 名 (默认 'jq', 须与 submit 同 session)
      poll_timeout   回测轮询总超时秒 (默认 900=15min)
      poll_interval  轮询间隔秒
      strategy_code  传入则写 strategy.py 副本 (None 跳过)
      skip_credit    True 跳过额度 spend (调试用)
      t0             submit 前的时刻 (None → 用本函数起点, 略低估 submit 时长)

    返回: {backtest_id, out_dir, metrics, runtime_min, status, total_returns}
    """
    if t0 is None:
        t0 = time.time()

    # browser name → ID (幂等: 已是 ID 直返; 跨进程 check 自解析)
    browser_id = resolve_browser_id(browser_id)

    # 8. 轮询结果
    st = poll_result(session, timeout=poll_timeout, interval=poll_interval)
    if st['status'] != 'COMPLETED':
        # FAILED 时自动抓错误日志附进报错 (2026-12-07 端到端实测: 迭代策略的命门.
        # 坑: 日志按钮上的 backtestid 可能是脏 id, 必须用 URL btid; 编译/首日崩溃
        # 的 Traceback 只在回测日志里, 页面 DOM 抓不到)
        err_tail = ''
        if st['status'] == 'FAILED':
            try:
                token = _eval('window.tokenData?window.tokenData.value:"NOTOKEN"', session)
                if token != 'NOTOKEN':
                    fail_dir = os.path.join(DEBUG_DIR, 'fail_log_%s' % btid[:8])
                    os.makedirs(fail_dir, exist_ok=True)
                    fetch_log_zip(session, btid, token, fail_dir)
                    log_path = os.path.join(fail_dir, 'log.txt')
                    if os.path.exists(log_path):
                        with open(log_path, encoding='utf-8', errors='replace') as f:
                            lines = f.read().splitlines()
                        # 取日志末尾 10 行: 崩溃堆栈的尾部 (user_code 帧 + TypeError 本体)
                        # 必然在文件最后; 聚宽引擎内部帧很长, 从 ERROR 行起截会被吃掉关键行
                        err_tail = ' | '.join(lines[-10:])[-800:]
            except Exception as e:
                err_tail = '(自动抓日志失败: %s)' % str(e)[:80]
        raise JqVerifyError('回测未完成 (%s): %s %s' % (st['status'], st, err_tail))

    # 8b. 锁定结果页 (poll 完成后聚宽会自动跳回列表页, 须 open detail URL 锁定
    #     才能读 stat-value 指标 + export 按钮, bug-054)
    open_result_page(browser_id, btid, session)

    # 9. 输出目录
    safe = re.sub(r'[^\w一-鿿\-]', '_', desc) if desc else ''
    dirname = '%s_%s' % (btid, safe) if safe else btid
    out_dir = os.path.join(JQ_EXPORTS, dirname)
    os.makedirs(out_dir, exist_ok=True)

    # 10. fetch 5 源 + 写 7 件套
    # 10a. metrics (DOM 原始)
    metrics = fetch_metrics_dom(session)
    # bug-058: poll_result 可对崩溃回测误判 COMPLETED (total_returns 瞬时非"--"),
    # 这里兜底: 指标全 "--" = 无有效结果 (策略崩溃/结果页未渲染) → 报错 + dump,
    # 不写空文件 + REVIEW (静默丢数据). 失败不记去重 → 调用方自然重试.
    if metrics.get('total_returns', '--') in ('', '--'):
        _dump_debug('metrics_all_placeholder', session)
        raise JqVerifyError(
            '回测完成但指标全 "--" (策略可能崩溃或结果页未渲染, 见 debug/)')
    with open(os.path.join(out_dir, 'metrics.json'), 'w', encoding='utf-8') as f:
        json.dump(metrics, f, ensure_ascii=False, indent=2)

    # 10b. 收益 CSV
    fetch_result_csv(session, btid, os.path.join(out_dir, 'result_daily.csv'))

    # 10c. 交易详情 (需按钮 backtestid, 与全局 btid 不同)
    btid_btn = _eval(
        'document.getElementById("export-transaction-button")?'
        'document.getElementById("export-transaction-button").getAttribute("backtestid"):"NOBTN"',
        session)
    if btid_btn != 'NOBTN':
        txn = fetch_json_api(session, btid_btn, 'transactionInfo')
        with open(os.path.join(out_dir, 'transactions_raw.json'), 'w', encoding='utf-8') as f:
            json.dump(txn, f, ensure_ascii=False)
        _txn_to_csv(txn, os.path.join(out_dir, 'transactions.csv'))
    else:
        sys.stderr.write('⚠️ 未找到交易导出按钮 (export-transaction-button)\n')

    # 10d. 持仓
    btid_pos = _eval(
        'document.getElementById("export-position-button")?'
        'document.getElementById("export-position-button").getAttribute("backtestid"):"NOBTN"',
        session)
    if btid_pos != 'NOBTN':
        pos = fetch_json_api(session, btid_pos, 'positionInfo')
        with open(os.path.join(out_dir, 'positions_raw.json'), 'w', encoding='utf-8') as f:
            json.dump(pos, f, ensure_ascii=False)
        _pos_to_csv(pos, os.path.join(out_dir, 'positions.csv'))
    else:
        sys.stderr.write('⚠️ 未找到持仓导出按钮 (export-position-button)\n')

    # 10e. 日志 (异步打包, 非致命)
    token = _eval('window.tokenData?window.tokenData.value:"NOTOKEN"', session)
    btid_log = _eval(
        'document.getElementById("export-log-button")?'
        'document.getElementById("export-log-button").getAttribute("backtestid"):"NOBTN"',
        session)
    if token != 'NOTOKEN' and btid_log != 'NOBTN':
        try:
            fetch_log_zip(session, btid_log, token, out_dir)
        except Exception as e:
            sys.stderr.write('⚠️ 日志抓取失败 (非致命): %s\n' % e)
    else:
        sys.stderr.write('⚠️ 跳过日志 (token=%s, log_btn=%s)\n' % (token, btid_log))

    # 10f. 策略代码副本
    if strategy_code:
        with open(os.path.join(out_dir, 'strategy.py'), 'w', encoding='utf-8') as f:
            f.write(strategy_code)

    # 11. 记账 + runtime (t0 取自 submit 前 → 全墙钟, 保守计 spend)
    elapsed_min = max(1, int((time.time() - t0) / 60))
    if not skip_credit:
        _spend_credit(elapsed_min)
    with open(os.path.join(out_dir, 'runtime_min.json'), 'w', encoding='utf-8') as f:
        json.dump({'runtime_min': elapsed_min, 'backtest_id': btid,
                   'ts': time.strftime('%Y-%m-%d %H:%M:%S'),
                   'total_returns': st.get('total_returns', '')}, f, ensure_ascii=False, indent=2)

    sys.stderr.write('[jq_verify] ✅ 完成 → %s (耗时 %d min)\n' % (out_dir, elapsed_min))
    return {'backtest_id': btid, 'out_dir': out_dir, 'metrics': metrics,
            'runtime_min': elapsed_min, 'status': 'COMPLETED',
            'total_returns': st.get('total_returns', '')}


def run_jq_backtest(strategy_code, start, end, browser_id,
                    initial_capital=1e6, desc='', benchmark='000300.XSHG',
                    session='jq', poll_timeout=900, poll_interval=15,
                    skip_credit=False, auto_new=True, name=None, reuse=None):
    """聚宽回测全流程 (sync 阻塞) = submit_backtest + check_backtest 串联.

    name/reuse 透传 submit_backtest (命名规范/就地改规范, 见其 docstring 与 SKILL.md).
    benchmark 参数历史遗留 (未用, 勿依赖).

    返回: {backtest_id, out_dir, metrics, runtime_min, status, total_returns}
    """
    t0 = time.time()
    btid = submit_backtest(strategy_code, start, end, browser_id,
                           initial_capital=initial_capital, session=session,
                           skip_credit=skip_credit, auto_new=auto_new,
                           name=name, reuse=reuse)
    return check_backtest(btid, browser_id, desc=desc, session=session,
                          poll_timeout=poll_timeout, poll_interval=poll_interval,
                          strategy_code=strategy_code, skip_credit=skip_credit, t0=t0)


# ============================================================
# CLI (plan Step2 手动跑通用)
# ============================================================

def main():
    ap = argparse.ArgumentParser(description='聚宽回测全流程封装 (jq_verify, skill 权威版)')
    ap.add_argument('--strategy', required=True, help='聚宽策略 .py 文件路径')
    ap.add_argument('--start', required=True, help='回测起始日期 YYYY-MM-DD')
    ap.add_argument('--end', required=True, help='回测结束日期 YYYY-MM-DD')
    ap.add_argument('--browser-id', required=True, help='chrome browser ID 或 name (browser-act browser list)')
    ap.add_argument('--desc', default='', help='输出目录后缀')
    ap.add_argument('--name', default=None,
                    help='聚宽策略名 (默认=脚本名去.py, 命名规范见 SKILL.md). 调试 bug 就地改时同名, 版本迭代 bump _vN')
    ap.add_argument('--reuse', default=None, metavar='ALGORITHM_ID',
                    help='复用已有策略 algorithmId 就地改代码 (踩坑#14: 调试 bug 不新建). 版本迭代不要用')
    ap.add_argument('--session', default='jq')
    ap.add_argument('--capital', type=float, default=1e6)
    ap.add_argument('--poll-timeout', type=int, default=900)
    ap.add_argument('--skip-credit', action='store_true', help='跳过额度检查 (调试)')
    ap.add_argument('--no-auto-new', action='store_true', help='不自动新建策略 (假定已在编辑器; 与 --reuse 互斥)')
    args = ap.parse_args()

    # 命名规范内化: --name 未传 -> 默认脚本名去 .py (local->jq 一致), 杜绝默认"这是一个简单的策略-N"
    if args.name is None:
        args.name = Path(args.strategy).stem
        sys.stderr.write('[jq_verify] --name 未传, 默认用脚本名命名: %s\n' % args.name)
    if args.reuse and args.no_auto_new:
        ap.error('--reuse 与 --no-auto-new 互斥 (reuse 已假定打开已有策略)')

    with open(args.strategy, encoding='utf-8') as f:
        code = f.read()

    result = run_jq_backtest(
        strategy_code=code, start=args.start, end=args.end,
        browser_id=args.browser_id, desc=args.desc, session=args.session,
        initial_capital=args.capital, poll_timeout=args.poll_timeout,
        skip_credit=args.skip_credit, auto_new=not args.no_auto_new,
        name=args.name, reuse=args.reuse)

    print('\n========== jq_verify 结果 ==========')
    print('backtest_id :', result['backtest_id'])
    print('out_dir     :', result['out_dir'])
    print('total_returns:', result['total_returns'])
    print('runtime_min :', result['runtime_min'])
    print('metrics keys:', list(result['metrics'].keys())[:8], '...')


if __name__ == '__main__':
    main()
