#!/usr/bin/env bash
# 一条命令跑完插件回归，输出可引用的计数。
#
#   DSH_TEST_PYTHON=/path/to/venv/bin/python bash test/run_all.sh
#
# DSH_TEST_PYTHON 指向一个装好 core/scripts/requirements.txt 的 Python；
# 不设时 3 个"真实服务"用例会失败——那是环境缺失，不是代码回归。
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$HERE")"
PY="${DSH_TEST_PYTHON:-python3}"
fail=0

echo "== Node =="
node --test "$HERE"/*.mjs 2>&1 | tail -n 12
[[ ${PIPESTATUS[0]} -eq 0 ]] || fail=1

echo
echo "== Python =="
if [[ -z "${DSH_TEST_PYTHON:-}" ]]; then
  echo "  提示：未设置 DSH_TEST_PYTHON，真实服务用例会失败（环境缺失）" >&2
fi
( cd "$ROOT" && PYTHONPATH=test PYTHONDONTWRITEBYTECODE=1 "$PY" -m unittest discover -s test -p '*_test.py' 2>&1 | tail -n 8 )
[[ ${PIPESTATUS[0]} -eq 0 ]] || fail=1

echo
if [[ $fail -eq 0 ]]; then echo "RESULT: PASS"; else echo "RESULT: FAIL"; fi
exit $fail
