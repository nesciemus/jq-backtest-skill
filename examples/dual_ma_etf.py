# -*- coding: utf-8 -*-
"""
双均线 ETF 策略 — jq-backtest 端到端验证用最简示例。

收盘价上穿 MA20 全仓买入，下穿 MA20 清仓。
仅用于验证 skill 全链路跑通（jq_verify.py 7 件套产物），不构成投资建议。

用法:
  python ~/.claude/skills/jq-backtest/jq_verify.py \
    --strategy examples/dual_ma_etf.py \
    --start 2024-01-01 --end 2024-06-30 \
    --browser-id jq-backtest --name dual_ma_etf
"""

from jqdata import *


def initialize(context):
    g.security = '159915.XSHE'           # 创业板 ETF
    set_benchmark('000300.XSHG')
    set_option('use_real_price', True)   # 动态复权（必须开启）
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
