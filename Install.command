#!/bin/bash
set -eu
cd "$(dirname "$0")"
cli="$(command -v codex || true)"
if [ -z "$cli" ]; then
  cli="/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"
fi
if [ ! -x "$cli" ]; then
  echo "Codex CLI not found. Run this script in a terminal with codex on PATH. / 未找到 Codex CLI。"
  exit 1
fi
"$cli" plugin marketplace add "$PWD"
"$cli" plugin add coanymodel@coanymodel-local
/usr/bin/python3 -I -B install_policy.py "$cli"
"$cli" plugin list -m coanymodel-local
echo "Keep this folder and run Console.command to add a model. / 保留本目录，运行 Console.command 添加模型。"
