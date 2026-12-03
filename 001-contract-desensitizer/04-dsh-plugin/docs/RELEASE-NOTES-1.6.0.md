# 文书脱敏工作台 v1.6.0

检测与改写引擎同步到 Desens Studio 1.7.2（`engine/vendor/`），两个引擎文件**逐字节一致**；PDF 合成从 reportlab 换成 Pillow。本版不发 Windows 包。

## 修了什么（每条都补了回归用例）

| 场景 | 之前 | 现在 |
|---|---|---|
| `1. 孙浩然  手机 138…` | 人名整条漏检 | 命中 |
| `制表人：赵敏` | 0 候选 | 命中（表单类标签必须带冒号） |
| `姓名：原高伟` | 姓氏表未收录 → 漏检 | 强标签放行，置信度 −0.1 |
| `联系人：黄志远手机：【138…】` | 人名漏检 | 命中 |
| 整行只有一个姓名 + 相邻联系电话 | 漏检 | 命中（正文短句仍不误报） |
| `2020.03 — 2025.09` | 被吃成 `[日期#1]25.09`，**原文被破坏** | 不再截断 |
| `…人民团体和商会应当依法登记` | 整句当机构名替换 | 不再误判 |

另同步：**IP 地址默认纳入识别**（DS v1.7.2 拍板：三段版本号 1.2.3 与日期不误伤，四段版本号仍可能命中，复核页可单条取消）；机构字号简称只对企业类主体生成、排除通用词字号；DOCX 表格按列头识别姓名列；PDF 掩码文字改用系统中文字体并按白块宽度自动缩字号。

## 结构性变化

- **引擎不再有插件侧改动**：`core/scripts/contract_redactor.py`、`contract_sensitive_detector.py` 与 DS 端同名文件 sha256 相同；`test/engine_sync_test.py` 会在 DS 仓库可见时断言这一点，防止手改。
- **保险库换成插件版 `_vault.py`**：API 与 DS 一致，但**明文落盘**。原因不是缺依赖——`cryptography` 是 `pdfminer.six` 的硬依赖，每个平台都装得到（实测新建 venv 即可用 Fernet）；真正的原因是插件支持"下载 JSON 映射"，落盘改密文要同时改下载、历史列表、内嵌还原三处读路径，属于产品行为变更，需单独发版并验证。切换条件写在文件头。
- **移除 `reportlab` 依赖**：PDF 合成改用 Pillow 后引擎已不再 import 它，但 `runtime.py` 的环境校验仍在检查它。一旦环境里是 reportlab 5.x（Python 3.9 下 import 即抛），校验会永远失败、每次启动重装。现在 requirements 与校验串都已去掉它。
- **PDF 换 Pillow**：包内 Python 3.9 装不了 reportlab 5.x，此前 PDF 脱敏在安装包里必然失败。现在所有页统一栅格化，输出无文字层，页面尺寸按 200dpi 换算保持原尺寸。

## 验证

```sh
DSH_TEST_PYTHON=/path/to/venv/bin/python bash test/run_all.sh
```

Node 48/48、Python 96/96（engine_sync 13 项、pdf_raster 1 项、docx_roundtrip 4 项；全部在**仅按 requirements 新建的 venv**里跑过）。
真实链路抽查：文本文书识别→脱敏→映射；手写文本 PDF 脱敏后文字层 0 字符、页面仍为 595×842pt。

## 未覆盖 / 已知取舍

- **映射未加密**（见上）。在切换前不要外发 `*.mapping.json`。
- 日期区间（`2020.03 — 2025.09`）现在**整段不命中**——这是 DS 端为避免截断做的取舍，两端一致；补 year-month 规则需在 DS 侧统一做。
- Windows 实机仍未验证（安装、首次准备、Excel、扫描页 OCR）。本版改动集中在 Python 端，未触碰宿主层。

## 安装

下载 `dsh-document-redactor-1.6.0.tgz`（494836 字节，49 个文件），在 DSH「插件 → 添加插件」填入完整路径；
升级前保留已有原件、映射文件与插件数据目录。

SHA-256：`d8f4392bd02c6e4cd42a9c02c01886c68736efbdf1b4cc05aa54e79dad6cc7b4`

打包脚本：`bash scripts/prepare_release.sh`（清缓存 → pack → 断言包内无 `__pycache__`/`.pyc` → 打印 sha256）。
