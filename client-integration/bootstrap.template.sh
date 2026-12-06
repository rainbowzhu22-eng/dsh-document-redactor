#!/bin/sh
set -eu
cd -- "$(dirname -- "$0")" || exit 1
redactor_base="${DOCUMENT_REDACTOR_INSTALL_BASE:-$HOME/Library/Application Support/Document Redactor Unified}"
redactor_arch="$(uname -m)"
case "$redactor_arch" in
 arm64) redactor_node_arch=arm64; redactor_node_sha='__NODE_ARM_SHA__'; redactor_py_arch='__PY_ARM_ASSET__'; redactor_py_sha='__PY_ARM_SHA__';;
 x86_64) redactor_node_arch=x64; redactor_node_sha='__NODE_X64_SHA__'; redactor_py_arch='__PY_X64_ASSET__'; redactor_py_sha='__PY_X64_SHA__';;
 *) printf '暂不支持这台电脑的处理器。\n'; exit 1;;
esac
mkdir -p "$redactor_base/runtimes"
redactor_stage=''
trap 'if [ -n "$redactor_stage" ]; then rm -rf -- "$redactor_stage"; fi' EXIT HUP INT TERM
redactor_download() {
 /usr/bin/curl --fail --location --max-time 180 --retry 0 --silent --show-error "$1" -o "$2"
 redactor_actual="$(/usr/bin/shasum -a 256 "$2")"
 [ "${redactor_actual%% *}" = "$3" ] || { printf '下载校验未通过，安装已停止。请稍后重试。\n'; exit 1; }
}
redactor_node=''
if [ "${DOCUMENT_REDACTOR_FORCE_MANAGED:-0}" != 1 ]; then
 for redactor_candidate in "$(command -v node 2>/dev/null || true)" /usr/local/bin/node /opt/homebrew/bin/node; do
  if [ -x "$redactor_candidate" ] && "$redactor_candidate" -e 'process.exit(Number(process.versions.node.split(".")[0])>=22?0:1)' 2>/dev/null; then redactor_node="$redactor_candidate";break;fi
 done
fi
if [ -z "$redactor_node" ]; then
 redactor_node_root="$redactor_base/runtimes/node-__NODE_VERSION__-$redactor_node_arch"
 redactor_node="$redactor_node_root/bin/node"
 if [ ! -x "$redactor_node" ]; then
  [ ! -e "$redactor_node_root" ] || { printf '已有运行环境目录不完整，已保留，请查看安装说明。\n';exit 1; }
  printf '正在准备工作台运行环境（首次安装需要联网）…\n'
  redactor_stage="$(mktemp -d "$redactor_base/runtimes/.node-XXXXXX")"
  redactor_download "https://nodejs.org/dist/v__NODE_VERSION__/node-v__NODE_VERSION__-darwin-$redactor_node_arch.tar.gz" "$redactor_stage/node.tar.gz" "$redactor_node_sha"
  mkdir "$redactor_stage/extracted"; /usr/bin/tar -xzf "$redactor_stage/node.tar.gz" --strip-components=1 -C "$redactor_stage/extracted"
  "$redactor_stage/extracted/bin/node" -e 'if(process.versions.node!=="__NODE_VERSION__")process.exit(1)'
  mv "$redactor_stage/extracted" "$redactor_node_root"
  rm -rf -- "$redactor_stage";redactor_stage=''
 fi
fi
redactor_python=''
if [ "${DOCUMENT_REDACTOR_FORCE_MANAGED:-0}" != 1 ]; then
 for redactor_candidate in "${DSH_REDACTOR_PYTHON:-}" '/Applications/Kimi.app/Contents/Resources/resources/daimon-bundle/runtime/python/cpython-3.12/bin/python3.12' /opt/homebrew/bin/python3.12 /usr/local/bin/python3.12 /opt/homebrew/bin/python3 /usr/local/bin/python3; do
  if [ -x "$redactor_candidate" ] && "$redactor_candidate" -I -c 'import sys,ssl,venv,ensurepip;assert sys.version_info>=(3,9)' 2>/dev/null;then redactor_python="$redactor_candidate";break;fi
 done
fi
if [ -z "$redactor_python" ]; then
 redactor_py_root="$redactor_base/runtimes/python-__PY_VERSION__-$redactor_node_arch"
 redactor_python="$redactor_py_root/python/bin/python3.12"
 if [ ! -x "$redactor_python" ]; then
  [ ! -e "$redactor_py_root" ] || { printf '已有文书环境目录不完整，已保留，请查看安装说明。\n';exit 1; }
  printf '正在准备文书处理环境…\n'
  redactor_stage="$(mktemp -d "$redactor_base/runtimes/.python-XXXXXX")"
  redactor_download "https://github.com/astral-sh/python-build-standalone/releases/download/__PY_RELEASE__/cpython-__PY_VERSION__%2B__PY_RELEASE__-$redactor_py_arch-install_only_stripped.tar.gz" "$redactor_stage/python.tar.gz" "$redactor_py_sha"
  mkdir "$redactor_stage/extracted";/usr/bin/tar -xzf "$redactor_stage/python.tar.gz" -C "$redactor_stage/extracted"
  "$redactor_stage/extracted/python/bin/python3.12" -I -c 'import ssl,sqlite3,venv,ensurepip'
  mv "$redactor_stage/extracted" "$redactor_py_root"
  rm -rf -- "$redactor_stage";redactor_stage=''
 fi
fi
export DSH_REDACTOR_PYTHON="$redactor_python"
printf '正在安装文书脱敏工作台并连接客户端…\n'
"$redactor_node" ./install.mjs --base "$redactor_base" "$@"
printf '\n安装完成。回到Kimi Work或Codex，说“打开文书脱敏工作台”。\n'
