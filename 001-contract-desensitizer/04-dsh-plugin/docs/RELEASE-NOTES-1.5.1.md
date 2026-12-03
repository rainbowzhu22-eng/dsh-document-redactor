# 文书脱敏工作台 v1.5.1 基线修复

本次不发新安装包，只修回归基线；产品行为与 1.5.0-dev.4 一致，下一版 `1.6.0` 才带引擎同步。

## 修了什么

- `test/interaction.test.mjs` 校验的合并源码摘要与实际文件不一致：`c552dc4`（卡号召回 / Amex 15 位）改了 `core/scripts/contract_sensitive_detector.py`，`core/RETURN-MERGE.json` 没同步。现已更新为实际 sha256，发布门禁恢复。
- `test/iteration140_test.py` 读取 `package/core/references/脱敏规则清单.md`——`package/` 是打包目录布局，仓库里是 `core/references/`，改为仓库路径。
- `test/org_scope_test.py` 把页面里的 `canvas.onpointerdown=` 片段放进 node vm 执行，mock 上下文缺 `sheets`；PDF 缩放功能引入 `sheets[0].page.page` 后该用例必失败，补齐 mock。
- `runtime.py` 启动时把 stdout/stderr 固定为 UTF-8（`errors="replace"`）。Windows 下方言代码页会把非 ASCII 输出打成 `UnicodeEncodeError`，输出内容与协议行本身不变。

## 怎么验证

```sh
DSH_TEST_PYTHON=/path/to/venv/bin/python bash test/run_all.sh
```

当前结果：Node 48/48、Python 78/78。未设置 `DSH_TEST_PYTHON` 时，3 个"真实服务"用例会失败（环境缺失，不是回归）。

## 说明

- 计数口径从此以 `test/run_all.sh` 的输出为准；历史发布说明里的 46/42、72/51 是不同时期的快照。
- `01-source/`、`03-skillhub/` 两个历史副本本次未改动。
