#!/bin/bash
# 把 start_browser.command 打包成一个双击/可被沙箱 agent `open` 的 .app（macOS）
#
# 用法:
#   bash make_launcher_app.command [输出路径]
#   默认输出: ~/Desktop/启动聚宽回测浏览器.app
#
# 为什么需要 .app 而不是直接 open 那个 .command:
#   沙箱里的进程用 `open` 打开 .command 时，若 Terminal 已在运行，系统要走
#   AppleEvent 把它交给 Terminal，而沙箱进程发 AppleEvent 会被拒（静默失败）。
#   一个独立的 .app 由 launchd 直接拉起，没有这个转发问题 —— 实测在沙箱内
#   `open` 可以正常触发，且不弹 Terminal 窗口。

set -e

HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="${1:-$HOME/Desktop/启动聚宽回测浏览器.app}"

if [ ! -f "$HERE/start_browser.command" ]; then
  echo "找不到 $HERE/start_browser.command"
  exit 1
fi

rm -rf "$OUT"
osacompile -o "$OUT" \
  -e 'do shell script "bash " & quoted form of (POSIX path of (path to resource "start_browser.command"))'

# 把启动脚本嵌进 app 内部，app 就不再依赖仓库路径
mkdir -p "$OUT/Contents/Resources"
cp "$HERE/start_browser.command" "$OUT/Contents/Resources/start_browser.command"
chmod +x "$OUT/Contents/Resources/start_browser.command"

echo "已生成: $OUT"
echo "双击它，或让沙箱里的 agent 执行: open \"$OUT\""
