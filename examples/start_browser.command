#!/bin/bash
# 双击启动「聚宽回测」专用浏览器（macOS）
#
# 为什么需要它:
#   本 skill 用 browser-act 驱动一个由它管理的 Chrome 实例。如果 agent 运行在
#   沙箱环境里（如 WorkBuddy），它自己拉不起 Chrome —— 沙箱会杀掉 Chrome 的
#   子进程（沙箱初始化失败 → Chrome SIGTRAP 崩溃）。
#   所以由用户在沙箱之外先把这个浏览器拉起来并手动登录聚宽，agent 只负责 attach
#   复用这个已经登录的浏览器，全程不再自己启动浏览器。
#
# 用法:
#   1. 双击本文件（它会打开一个终端窗口并拉起 Chrome）
#   2. 在弹出的 Chrome 窗口里登录聚宽
#   3. 窗口最小化即可，不要关闭 —— 聚宽登录态只保存在这个 Chrome 进程里
#   4. 切到 WorkBuddy / 其他 agent 跑回测; 浏览器被关掉就再双击本文件
#
# 浏览器 ID:
#   默认取 browser-act 里唯一的 chrome 实例; 有多个实例时用环境变量指定:
#   JQ_BROWSER_ID=chrome_local_xxx bash start_browser.command

set -e

export PATH="$HOME/.local/bin:$PATH"

LOGIN_URL="https://www.joinquant.com/user/login/index"

if ! command -v browser-act >/dev/null 2>&1; then
  echo "找不到 browser-act。请先按 SETUP.md 安装: uv tool install browser-act-cli --python 3.12"
  read -r -p "按回车退出..."
  exit 1
fi

BROWSER_ID="${JQ_BROWSER_ID:-}"
if [ -z "$BROWSER_ID" ]; then
  BROWSER_ID=$(browser-act browser list 2>/dev/null | sed -n 's/.*id=\([^ ]*\).*type=chrome.*/\1/p' | head -1)
fi

if [ -z "$BROWSER_ID" ]; then
  echo "没有找到 chrome 类型的浏览器实例。请先按 SETUP.md 创建，或设置 JQ_BROWSER_ID。"
  browser-act browser list 2>/dev/null || true
  read -r -p "按回车退出..."
  exit 1
fi

echo "启动浏览器 $BROWSER_ID ..."
browser-act --session jq browser open "$BROWSER_ID" "$LOGIN_URL" --headed

echo
echo "已在 Chrome 中打开聚宽登录页。"
echo "登录后把窗口最小化即可（不要关闭，登录态只保存在这个进程里）。"
echo "之后回到 WorkBuddy 直接让 agent 跑回测，它会自动连接这个浏览器。"
echo
echo "本终端窗口可以关闭。"
