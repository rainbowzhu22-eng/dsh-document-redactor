---
name: document-redaction
description: Open the local document redaction workbench and assist with user-reviewed rules in WorkBuddy.
version: {{VERSION}}
---

# 文书脱敏工作台

用户说“打开文书脱敏工具”时调用 redaction_open，由工作台自动准备本机环境，随后由用户上传、识别、人工复核并导出。macOS和Windows无需预装Python或Git，Node由WorkBuddy准备；首次联网可能稍候，失败时在页面重试。首次使用仍须遵守宿主的安装与信任确认。

- redaction_open（无参数）：打开原生工作台，开始首次环境准备。
- redaction_status（无参数）：返回最小运行／准备状态，不含文书。
- redaction_close（无参数）：停止本会话的处理服务，保留项目。
- redaction_rules_context（无参数）：仅在用户已在工作台填写需求并点击生成后读取本次规则指令，返回规则与主动填写的需求，不含文书。
- redaction_rules_submit（id, plan）：提交JSON方案供校验、差异预览；plan含summary及最多12项before/after edits。不能代用户确认应用或回退。

原文、候选原值、映射和导出留在本机；不读取处理目录或把文书复制到聊天。规则任务仅使用本连接器实际发现的context和submit工具，不读文件、终端、网络或其他工具；提交后等待人工确认。取消或超时的请求不可继续提交。

仅处理用户选择的文件，保留原件；安装和业务失败不等于已完成。原生工作区可用宿主的全屏与返回控件。文书脱敏始终免费。
