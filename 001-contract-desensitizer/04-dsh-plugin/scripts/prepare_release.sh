#!/usr/bin/env bash
# 打插件 TGZ 并做发布前检查：清缓存 → pack → 断言无缓存/临时文件 → 打印 sha256。
#
#   bash scripts/prepare_release.sh
#
# 为什么需要它：package.json 的 files 白名单优先于 .gitignore，core/ 下的
# __pycache__/*.pyc 会被打进包（2026-12-03 实测混入一个 3.13 的 pyc）。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

find . -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
find . -name '*.pyc' -delete 2>/dev/null || true

mkdir -p dist
rm -f dist/*.tgz
npm pack --pack-destination dist >/dev/null 2>&1 || npm pack --pack-destination dist

TGZ="$(ls -t dist/*.tgz | head -1)"
echo "artifact: $TGZ"

if tar -tzf "$TGZ" | grep -Eq '__pycache__|\.pyc$|\.DS_Store|/\.git/'; then
  echo "FAIL: 安装包内混入缓存/临时文件" >&2
  tar -tzf "$TGZ" | grep -E '__pycache__|\.pyc$|\.DS_Store' >&2
  exit 1
fi
tar -tzf "$TGZ" | sed 's|^package/||' | grep -q '^core/scripts/_vault.py$' \
  || { echo "FAIL: 缺少 core/scripts/_vault.py" >&2; exit 1; }

echo "files: $(tar -tzf "$TGZ" | wc -l | tr -d ' ')"
command -v shasum >/dev/null && shasum -a 256 "$TGZ"
command -v sha256sum >/dev/null && sha256sum "$TGZ"
