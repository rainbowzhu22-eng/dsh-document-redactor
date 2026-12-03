#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""插件版保险库：与 DS 同 API，但**明文落盘**（加密能力暂未启用）。

为什么是这个形状
----------------
`contract_redactor.py` / `contract_sensitive_detector.py` 与
`desens-studio/engine/vendor/` 里的同名文件**逐字节一致**（见 test/engine_sync_test.py）。
两个文件都 `import _vault as VAULT`，所以只要本模块提供同名同签名的函数，
引擎源码就不需要为插件改一个字——升级同步 = `cp` 两个文件。

落盘形态决策（2026-12-03）
--------------------
DS 端 v1.6.5 起用 Fernet 加密 mapping / 审计日志，密钥在应用数据目录的
`vault.key`。插件端暂不启用，原因：

1. `cryptography` 不在 `core/scripts/requirements.txt`（只出现在 macOS 的
   `constraints.txt` 冻结清单里），Windows 首次准备不会装，脱敏会直接
   ImportError——而 Windows 正是当前没有实机可验的那条线；
2. 插件的 mapping 会被用户经「下载 JSON 格式的映射文件」直接打开，
   落盘改密文后需要同时改下载、历史列表、内嵌还原三处读路径。

因此本模块**故意**保持明文，并在 `available()` 返回 False 表明未加密。
若要切到真加密：用 DS 的 `_vault.py` 覆盖本文件，补齐 `key_path()`（指向
插件数据目录）与 requirements 里的 `cryptography`，再改三处读路径。

边界（如实说明）
----------------
本模块不做任何加密：mapping / 日志里的占位符↔原文对照在磁盘上可读。
这是与 DS 端的**已知差异**，不是遗漏；发版说明中必须写明。
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

# 与 DS 端保持同名属性：DS 用它会话判断"内嵌 mapping 是否已加密"。
# 这里给空前缀，`raw.startswith(b"")` 恒真，随后走恒等 "解密" —— 等价于直接
# 按 UTF-8 明文解析，不改变内嵌 mapping 的现有格式。
_MAGIC = b""


class _IdentityCipher:
    """恒等密码：让 DS 的 encrypt/decrypt 调用点保持可运行，语义为明文。"""

    def encrypt(self, data: bytes) -> bytes:
        return data

    def decrypt(self, data: bytes) -> bytes:
        return data


def _fernet() -> "_IdentityCipher":
    return _IdentityCipher()


def available() -> bool:
    """插件版未启用加密。"""
    return False


def key_path() -> Path:
    """未启用加密时没有密钥；保留函数以对齐 DS 的导入面。"""
    raise RuntimeError("插件版保险库未启用加密，没有密钥文件")


def is_encrypted(path) -> bool:
    return False


def dump(obj: Any, path, indent: int = 2) -> str:
    """明文原子写 JSON（原子性沿用 DS 的实现，避免并发读到半截文件）。"""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, stage = tempfile.mkstemp(prefix=".json-", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump(obj, f, ensure_ascii=False, indent=indent)
            f.flush()
            os.fsync(f.fileno())
        os.replace(stage, p)
    except Exception:
        if os.path.exists(stage):
            os.unlink(stage)
        raise
    return str(p)


def load(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def dump_text(text: str, path) -> str:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, stage = tempfile.mkstemp(prefix=".log-", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(stage, p)
    except Exception:
        if os.path.exists(stage):
            os.unlink(stage)
        raise
    return str(p)


def load_text(path) -> str:
    with open(path, "r", encoding="utf-8") as f:
        return f.read()
