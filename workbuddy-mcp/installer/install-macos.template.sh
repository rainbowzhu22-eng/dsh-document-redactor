#!/bin/sh
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
base=${WORKBUDDY_REDACTOR_INSTALL_BASE:-"$HOME/Library/Application Support/WorkBuddy Document Redactor Beta"}
node_bin=''
fail(){ echo "安装尚未完成：$*。请检查网络后再次双击；已准备的环境会保留。"; exit 1; }
compatible(){ "$1" -e 'let v=process.versions.node.split(".").map(Number);process.exit(v[0]>22||v[0]===22&&v[1]>=19?0:1)' >/dev/null 2>&1; }
if [ "${WORKBUDDY_REDACTOR_FORCE_MANAGED:-0}" != 1 ]; then
 for candidate in "$(command -v node 2>/dev/null || true)" /usr/local/bin/node /opt/homebrew/bin/node; do
  if [ -n "$candidate" ] && [ -x "$candidate" ] && compatible "$candidate"; then node_bin=$candidate; break; fi
 done
fi
if [ -z "$node_bin" ]; then
 case "$(uname -m)" in arm64) arch=arm64; digest=__NODE_ARM_SHA__;; x86_64) arch=x64; digest=__NODE_X64_SHA__;; *) fail '此电脑架构尚不支持';; esac
 runtime="$base/runtimes/node-__NODE_VERSION__-$arch"
 if [ -x "$runtime/bin/node" ] && compatible "$runtime/bin/node"; then node_bin="$runtime/bin/node";
 else
  mkdir -p "$base/runtimes"; stage=$(mktemp -d "$base/runtimes/.node-XXXXXX")
  trap 'rm -rf "$stage"' EXIT HUP INT TERM
  echo '首次安装：正在自动准备运行环境，请稍候…'
  curl --fail --location --retry 1 --connect-timeout 20 --max-time 600 --output "$stage/node.tgz" "https://nodejs.org/dist/v__NODE_VERSION__/node-v__NODE_VERSION__-darwin-$arch.tar.gz" || fail '运行环境下载失败'
  actual=$(shasum -a 256 "$stage/node.tgz" | cut -d ' ' -f 1)
  [ "$actual" = "$digest" ] || fail '运行环境校验失败'
  tar -xzf "$stage/node.tgz" -C "$stage" || fail '运行环境解包失败'
  [ ! -e "$runtime" ] || fail '已有运行环境异常，已保留，请联系维护者'
  mv "$stage/node-v__NODE_VERSION__-darwin-$arch" "$runtime"; node_bin="$runtime/bin/node"
  rm -rf "$stage"; trap - EXIT HUP INT TERM
 fi
fi
"$node_bin" ./install.mjs --base "$base" "$@"
if [ "${WORKBUDDY_REDACTOR_NONINTERACTIVE:-0}" != 1 ]; then printf '\n按回车关闭此窗口…'; read -r ignored || true; fi
