#!/bin/zsh
set -eu
tool_dir="$(cd -- "$(dirname -- "$0")" && pwd)"
for py in "$tool_dir/runtime/bin/python3.12" "$tool_dir/runtime/bin/python3" "$(command -v python3 2>/dev/null)" /usr/bin/python3; do
    if [[ -n "$py" && -x "$py" ]] && "$py" -I -S -B -c 'import sys, http.server, xml.parsers.expat; assert sys.version_info >= (3, 10)' >/dev/null 2>&1; then
        if "$py" -I -S -B "$tool_dir/launcher.py" "$@"; then
            exit 0
        fi
        print '启动没有完成，请查看上方提示。'
        read -r '?按回车关闭窗口…'
        exit 2
    fi
done
print '未找到 Python 3.10 及以上运行环境。请安装 Python 3.10+ 或使用完整独立使用包。'
read -r '?按回车关闭窗口…'
exit 2
