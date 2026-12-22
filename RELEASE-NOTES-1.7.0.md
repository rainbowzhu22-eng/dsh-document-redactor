# 文书脱敏工作台 1.7.0 更新说明

本版将此前已确认的下载目录、识别明细、历史回看和判决识别修复一起发布，并保留1.6.3的Word导出修复。

- **直接选择保存目录**：从下载、桌面等常用位置逐级浏览，选择当前文件夹；手动输入路径仍为可选方式。取消选择保留原位置，同名文件另存并自动编号。所选目录在本次工作台中对后续保存生效。
- **识别明细与精确选择**：展开类型查看完整明细，可逐处取消或恢复，也可一次处理本文同类型的相同文本。原文高亮、预览和导出数量随选择更新。
- **历史选项回看**：成功导出后保存当次策略、类型、逐处选择及处理结果；历史详情只读，不会重新识别或修改文件。旧记录缺少快照时会说明，不能补造当时选择。
- **判决姓名识别**：改善审判长、审判员、代理审判员、书记员落款，以及当事人和正文司法人员姓名的识别，兼容水平空格排版。
- **法院和案号范围**：修复法院名吞入“不服”等邻近正文；补齐PDF同页同块相邻对齐行中的跨行案号，并按两段真实位置处理。
- **保留1.6.3修复**：内容控件静态排版不再误拦截；受支持图片替代文字和标题参与识别、脱敏及还原，原文残留检查继续保留。

## 下载安装

| 使用入口 | 安装包 | 平台 |
|---|---|---|
| WorkBuddy | [document-redactor-1.7.0-workbuddy.tar.gz](https://github.com/rainbowzhu22-eng/dsh-document-redactor/releases/download/v1.7.0/document-redactor-1.7.0-workbuddy.tar.gz) | Mac／Windows |
| Kimi Work、Codex | [document-redactor-1.7.0-kimi-codex-macos.tar.gz](https://github.com/rainbowzhu22-eng/dsh-document-redactor/releases/download/v1.7.0/document-redactor-1.7.0-kimi-codex-macos.tar.gz) | Mac |
| DSH | [dsh-document-redactor-1.7.0.tgz](https://github.com/rainbowzhu22-eng/dsh-document-redactor/releases/download/v1.7.0/dsh-document-redactor-1.7.0.tgz) | Mac／Windows |

[SHA256校验文件](https://github.com/rainbowzhu22-eng/dsh-document-redactor/releases/download/v1.7.0/SHA256SUMS-1.7.0.txt) · [安装图解](https://xingchendata.com/dsh-document-redactor.html)

更新前结束当前处理并保留文书、历史数据和还原映射。WorkBuddy解压后双击对应的Mac或Windows安装文件；如果只得到`.tar`，继续解压。升级后正常退出客户端再打开，按提示信任连接器并新建任务。Kimi Work／Codex使用共用Mac安装包；DSH的TGZ保持原样，在插件管理页卸载旧插件、保留数据后添加新版。

请关闭旧工作台页面，重新上传原文件复核。新规则不会自动改写旧导出文件。工作台始终免费，普通识别和脱敏在本机处理，无需填写模型Key。映射含原文，请单独保管。

## 本轮验收与边界

完成Python143项、Node85项、安装器10项唯一检查。首轮发现两项旧测试夹具／断言不适配已确认功能，校正并增加保存分支断言后，仅复测受影响项；生产代码未因此改动，首次日志保留。三类最终包各组装一次，核对51个引擎文件及各客户端运行时来源校验值。

从最终WorkBuddy包解出的实际引擎和运行时，在Mac内嵌浏览器完成33处合成Word的明细复核：单处取消及同值取消后替换31处、跳过0处；目录点选、取消保留原目录、切换后另存和同名保护通过。三个保存副本与正式导出逐字节一致，默认不额外保存映射；只读历史选项与结果一致，还原正文与原文一致。验收复用了本机既有Python依赖准备，未改文书处理代码。

同一最终包经正式HTTP接口重新处理已留存的两页PDF，未补词、未补框：35处姓名、3处案号、3处法院名处理成功；一处低置信度普通词“陈述”明确保留后导出。独立原文位置、导出像素、OCR及结构核验通过，未发现三类目标或案号片段残留，“不服”等邻近正文保留，HTTP下载件与正式输出一致。

未取得用户发生报错的Word原件，不能保证现场所有文件都属于已修复结构；自动目录尚未认定为截图报错原因。复杂对象关系、未知控件结构仍按既有安全边界处理。图内文字和自动识别遗漏仍需人工复核。本轮未新增Windows或四个原生客户端GUI全流程矩阵；安装执行代码未变，相关平台安装能力沿用既有证据，并完成本轮安装器检查。
