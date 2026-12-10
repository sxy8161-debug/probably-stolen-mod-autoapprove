#!/usr/bin/env bash
# Probably Stolen 模组免审阅自动加载 —— Linux / macOS / Steam Deck 一键脚本
set -e
cd "$(dirname "$0")"

if command -v python3 >/dev/null 2>&1; then
  exec python3 patch_mods.py "$@"
elif command -v python >/dev/null 2>&1; then
  exec python patch_mods.py "$@"
else
  echo "没找到 python3。请先安装 Python 3。"
  echo "  Steam Deck / Arch : sudo pacman -S python"
  echo "  Ubuntu / Debian   : sudo apt install python3"
  echo "  macOS             : brew install python3"
  exit 1
fi
