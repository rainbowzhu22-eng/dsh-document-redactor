# 1.6.0 发版手册

## 现状（2026-12-03 晚）

`rainbowzhu22-eng/dsh-document-redactor` 对本机身份 `yuangaowei123-spec` 只读
（`permissions.push = false`，public 仓库默认如此）。已改走 **fork + PR**：

- fork：`git@github.com:yuangaowei123-spec/dsh-document-redactor.git`（push 已验证可用）
- 分支：`feat/engine-sync-1.6.0`（11 个提交）已推送
- PR：<https://github.com/rainbowzhu22-eng/dsh-document-redactor/pull/7>
- 另推了 `feat/vault-encryption` 到 fork 作备份（未开 PR，等决策）

## 一、日常推送

```bash
cd ~/WorkBuddy/2026-11-27-18-22-40/dsh-document-redactor
git push fork <branch>        # fork 已加为 remote，SSH
```

新增提交会自动更新 PR，不需要重开。

## 二、合并与发版（**需要上游写权限**）

合并、打 tag、发 Release 都在上游仓库完成，本机身份无权限，需要
`rainbowzhu22-eng` 执行（或先加 Collaborator）：

```bash
git checkout main && git merge --no-ff feat/engine-sync-1.6.0
git push origin main
git tag -a v1.6.0 -m "文书脱敏工作台 1.6.0：引擎同步 desens-studio 1.7.1"
git push origin v1.6.0

gh release create v1.6.0 \
  001-contract-desensitizer/04-dsh-plugin/dist/dsh-document-redactor-1.6.0.tgz \
  --repo rainbowzhu22-eng/dsh-document-redactor \
  --title "文书脱敏工作台 v1.6.0" \
  --notes-file 001-contract-desensitizer/04-dsh-plugin/docs/RELEASE-NOTES-1.6.0.md \
  --prerelease
```

安装包：49 文件 / 494,836 字节 / sha256 `d8f4392bd02c6e4cd42a9c02c01886c68736efbdf1b4cc05aa54e79dad6cc7b4`。
重新构建：`bash scripts/prepare_release.sh`。

## 三、Windows 验收

打包好的验收包：`dist/windows-test-bundle.zip`（安装包 + `windows_verify.ps1` +
`README-windows.md`），拷到 Windows 机器解压即用，步骤见包内说明。

## 四、CI 现状（如实说明）

- PR 上的 **Open Source Gate** 处于 `action_required`：来自 fork 的 PR 首次运行
  工作流需要上游维护者点一次批准。
- 新增的 **windows-engine.yml** 目前无法在 fork 手动触发——`workflow_dispatch`
  要求该工作流出现在仓库**默认分支**上；它随 PR 合并后才会进入默认分支。
  因此 Windows 的自动化证据要么等合并，要么靠 `windows_verify.ps1` 在真机跑。

## 五、以后同步引擎

```bash
bash scripts/sync_engine.sh --check   # 只比对（可进 CI）
bash scripts/sync_engine.sh           # 复制两个文件并刷新 RETURN-MERGE 哈希
DSH_TEST_PYTHON=<venv-python> bash test/run_all.sh
```

分叉只允许出现在 `core/scripts/_vault.py`；若 DS 侧新增了 `_vault` 的用法，
脚本末尾会提示重新评估插件版实现。

## 六、已知未做

- 映射加密：见 `docs/DECISION-vault-encryption.md`（实现在 `feat/vault-encryption`）。
- `01-source/` 与 `03-skillhub/` 两个历史副本的检测规则仍是旧版；
  SkillHub 产品要跟需另起一轮，发布节奏与插件不同。
