# 1.6.0 发版手册（需要写权限的账号执行）

## 为什么要有这一页

交接后本机 `git push` 被拒：

```
ERROR: Permission to rainbowzhu22-eng/dsh-document-redactor.git denied to yuangaowei123-spec.
```

本机 `gh auth status` 登录的是 `yuangaowei123-spec`（对上游仓库 `permissions.push = false`），
只能读。代码、回归、安装包都已在本地就绪，**只差推送与发布**。

## 一、推送（任选其一）

**A. 给 `yuangaowei123-spec` 加写权限/协作邀请**，然后：

```bash
cd ~/WorkBuddy/2026-11-27-18-22-40/dsh-document-redactor
# 本仓库纪律：remote 用 SSH，且 HTTPS 大 POST 会挂（HTTP2 framing layer）
git remote set-url origin git@github.com:rainbowzhu22-eng/dsh-document-redactor.git
git push origin fix/baseline-1.5.1
git push origin feat/engine-sync-1.6.0
```

**B. 用 `rainbowzhu22-eng` 账号执行**同样的两条推送。

**C. 从本机导出补丁，在能写的环境应用**：

```bash
git format-patch ce9b040..feat/engine-sync-1.6.0 -o /tmp/redactor-1.6.0-patches
```

## 二、合并与打标签

```bash
git checkout main && git merge --no-ff feat/engine-sync-1.6.0
git push origin main
git tag -a v1.6.0 -m "文书脱敏工作台 1.6.0：引擎同步 desens-studio 1.7.1"
git push origin v1.6.0
```

## 三、发布

安装包已构建并校验（`dist/dsh-document-redactor-1.6.0.tgz`，
49 文件 / 494,620 字节 / sha256 `f328acb9…`）。重新构建：

```bash
bash 001-contract-desensitizer/04-dsh-plugin/scripts/prepare_release.sh
```

发布（**预发布**，因为 Windows 实机闭环未完成）：

```bash
gh release create v1.6.0 \
  001-contract-desensitizer/04-dsh-plugin/dist/dsh-document-redactor-1.6.0.tgz \
  --repo rainbowzhu22-eng/dsh-document-redactor \
  --title "文书脱敏工作台 v1.6.0" \
  --notes-file 001-contract-desensitizer/04-dsh-plugin/docs/RELEASE-NOTES-1.6.0.md \
  --prerelease
```

发布后回读：

```bash
gh release view v1.6.0 --repo rainbowzhu22-eng/dsh-document-redactor --json isPrerelease,assets
```

## 四、Windows 闭环（发布后）

1. 在 Windows 机器上装 TGZ，让 DSH 完成首次准备；
2. 运行 `scripts\windows_verify.ps1`（自动化部分：依赖导入、OCR 后端、回归）；
3. 按脚本末尾清单人工过一遍五格式 + 扫描页 + 删除项目；
4. 结果回写本文件或 RELEASE-NOTES。

## 四·补充：以后每次同步引擎

```bash
bash scripts/sync_engine.sh --check   # 只比对（可进 CI）
bash scripts/sync_engine.sh           # 复制两个文件并刷新 RETURN-MERGE 哈希
DSH_TEST_PYTHON=<venv-python> bash test/run_all.sh
```

分叉只允许出现在 `core/scripts/_vault.py`；若 DS 侧新增了 `_vault` 的用法，
脚本末尾会提示重新评估插件版明文实现。

## 五、已知未做

- 加密（`_vault.py` 仍是明文）：需先补 `cryptography` 到 `requirements.txt`，
  再改下载/历史/内嵌三处读路径，单独发版。
- `01-source/` 与 `03-skillhub/` 两个历史副本**未同步**本次检测规则改动；
  SkillHub 那个产品要跟，需另起一轮（它们的发布节奏与插件不同）。
