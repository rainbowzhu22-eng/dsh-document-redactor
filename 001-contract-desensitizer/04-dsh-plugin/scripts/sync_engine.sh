#!/usr/bin/env bash
# 从 desens-studio 单向同步引擎，并校验"逐字节一致"这个前提。
#
#   bash scripts/sync_engine.sh --check   # 只比对，不一致时非 0 退出（可进 CI）
#   bash scripts/sync_engine.sh           # 复制两个文件 + 刷新 RETURN-MERGE 哈希
#
# 引擎唯一真源是 DS 仓库的 engine/vendor/；插件只允许通过本脚本同步，
# 不在插件侧手改检测/改写语义（_vault.py 是唯一的插件侧实现，改它需另议）。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENDOR="${DS_ENGINE_VENDOR:-$HOME/WorkBuddy/2026-11-27-18-22-40/desens-studio/engine/vendor}"
FILES=(contract_redactor.py contract_sensitive_detector.py)
MODE="${1:-sync}"

[[ -f "$VENDOR/contract_redactor.py" ]] || { echo "找不到 DS 引擎：$VENDOR" >&2; exit 2; }

hash_of() { if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi; }

drift=0
for f in "${FILES[@]}"; do
  a="$(hash_of "$ROOT/core/scripts/$f")"
  b="$(hash_of "$VENDOR/$f")"
  if [[ "$a" == "$b" ]]; then
    echo "  [same] $f  ${a:0:12}"
  else
    echo "  [DIFF] $f  plugin=${a:0:12} ds=${b:0:12}"
    drift=1
  fi
done

if [[ "$MODE" == "--check" ]]; then
  [[ $drift -eq 0 ]] || { echo "引擎与 DS 不一致，请执行 scripts/sync_engine.sh" >&2; exit 1; }
  echo "引擎一致。"
  exit 0
fi

if [[ $drift -eq 0 ]]; then
  echo "无需同步。"
  exit 0
fi

for f in "${FILES[@]}"; do cp "$VENDOR/$f" "$ROOT/core/scripts/$f"; done
echo "已复制 ${#FILES[@]} 个文件，刷新 RETURN-MERGE.json 哈希…"

python3 - "$ROOT" <<'PY'
import hashlib, json, pathlib, sys
root = pathlib.Path(sys.argv[1])
man = root / 'core/RETURN-MERGE.json'
data = json.loads(man.read_text())
changed = []
for rel in list(data['files']):
    fp = root / 'core' / rel
    if not fp.exists():
        continue
    actual = hashlib.sha256(fp.read_bytes()).hexdigest()
    if actual != data['files'][rel]:
        data['files'][rel] = actual
        changed.append(rel)
man.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
print('刷新:', changed or '无')
PY

echo
echo "下一步：DSH_TEST_PYTHON=<venv-python> bash test/run_all.sh"
echo "注意：DS 若新增了 _vault 的用法，插件版 core/scripts/_vault.py 需要同步评估。"
