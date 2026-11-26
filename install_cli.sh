#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
BIN_DIR="${HOME}/.local/bin"
SKILL_DIR="${HOME}/.agents/skills/typecraft"

chmod +x "${REPO_DIR}/cli.py"
mkdir -p "${BIN_DIR}"
ln -sf "${REPO_DIR}/cli.py" "${BIN_DIR}/typecraft"
echo "已安装全局命令：${BIN_DIR}/typecraft -> ${REPO_DIR}/cli.py"

if [[ -d "${REPO_DIR}/skills/typecraft" ]]; then
  mkdir -p "${SKILL_DIR}"
  cp -Rf "${REPO_DIR}/skills/typecraft/." "${SKILL_DIR}/"
  python3 -c '
from pathlib import Path
import sys
skill_file = Path(sys.argv[1])
repo_dir = sys.argv[2]
text = skill_file.read_text(encoding="utf-8")
skill_file.write_text(text.replace("<TYPECRAFT_REPO>", repo_dir), encoding="utf-8")
' "${SKILL_DIR}/SKILL.md" "${REPO_DIR}"
  echo "已同步 Agent Skill（含 references）：${SKILL_DIR}/"
fi

if ! command -v typecraft >/dev/null 2>&1; then
  echo "提示：请确认 ${BIN_DIR} 已加入 PATH（例如 export PATH=\"\$HOME/.local/bin:\$PATH\"）。"
else
  echo "验证成功：$(typecraft --version)"
fi
