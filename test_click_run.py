#!/usr/bin/env python3
"""极简诊断: click_run 到底点了"编译运行"还是"完整回测".

背景: 旧版 jq_verify.click_run 直接调聚宽官方 handleBuildBacktest, 曾被页面
状态误判为"运行回测", 实际点成了"编译运行" (踩坑#22). 本脚本不实际提交
回测 (省额度), 只做只读诊断, 定位真相:

  1. handleBuildBacktest 函数是否存在  (聚宽改版改函数名 -> NO_FUNC = click_run 必 raise)
  2. #code textarea 是否在 + closest(form) 是否在  (handleBuildBacktest 序列化目标)
  3. 编译运行(#buildBtn) vs 完整回测(#daily-new-backtest-button) 两个按钮的 DOM 状态
  4. handleBuildBacktest 内部 POST 的 URL  (确认是完整回测还是编译运行)
  5. 当前页面 URL                     (确认在编辑页, 非 detail/list)

前提: chrome 实例 (jq-backtest) 已登录聚宽 + session=jq 已开在【某策略编辑页】.
用法:
  python ~/.claude/skills/jq-backtest/test_click_run.py
"""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import jq_verify as q

SESSION = 'jq'


def show(label, js):
    try:
        print('%-44s %s' % (label, q._eval(js, SESSION)))
    except Exception as e:
        print('%-44s [ERR] %s' % (label, str(e)[:200]))


print('=== 1. handleBuildBacktest 是否存在 (核心: 不存在=聚宽改版, click_run 必 raise) ===')
show('typeof handleBuildBacktest', 'typeof handleBuildBacktest')
show('typeof jQuery', 'typeof jQuery')

print('\n=== 2. #code + closest(form) (handleBuildBacktest 序列化目标) ===')
show('#code textarea 长度 (平安银行模板~2355)',
     '(function(){var c=document.getElementById("code");return c?"len="+c.value.length:"NO_CODE";})()')
show('#code closest(form)',
     '(function(){var f=jQuery("#code").closest("form");return f&&f.length?"FORM_OK":"NO_FORM";})()')

print('\n=== 3. 两个按钮 DOM: buildBtn=编译运行 / daily-new-backtest=完整回测 ===')
show('buildBtn (编译运行)',
     '(function(){var b=document.getElementById("buildBtn");return b?JSON.stringify({id:b.id,text:b.textContent.trim().slice(0,16)}):"ABSENT";})()')
show('daily-new-backtest (完整回测)',
     '(function(){var d=document.getElementById("daily-new-backtest-button");return d?JSON.stringify({id:d.id,text:d.textContent.trim().slice(0,16)}):"ABSENT";})()')

print('\n=== 4. handleBuildBacktest 内部 POST URL (跳 detail=完整回测) ===')
show('handleBuildBacktest 源码前400字',
     'handleBuildBacktest.toString().slice(0,400)')

print('\n=== 5. 当前 URL (确认在编辑页) ===')
show('location.href', 'location.href')

print('\n=== 判读 ===')
print('- handleBuildBacktest=function + 跳 detail -> click_run 走完整回测, 代码路对')
print('- 编译运行来自手动回退流程: buildBtn(编译运行) 与 daily-new(运行回测) 文本都含"运行",')
print('  _find_index("运行") 命中靠前的 buildBtn -> 点成编译运行 (踩坑#22)')
print('- 本脚本不提交回测, 不扣额度. 真跑一次完整回测验证 7 件套, 用 jq_verify.submit_backtest.')
