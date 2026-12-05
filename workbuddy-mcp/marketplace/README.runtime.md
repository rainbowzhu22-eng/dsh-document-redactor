# 文书脱敏工作台 · WorkBuddy

版本 {{VERSION}}，复用脱敏引擎 {{ENGINE_VERSION}}。文书脱敏始终免费。

在 WorkBuddy {{MIN_WORKBUDDY}} 或更新版本中安装、启用插件并完成宿主的信任确认后，说“打开文书脱敏工具”。首次打开会联网准备本机环境和处理组件，页面显示进度；无需另装 Python 或 Git。完成后上传文书、查看识别结果、人工复核，再正式导出。首次测试建议使用合成文件。

支持 macOS Apple Silicon／Intel、Windows x64。Node 运行时由 WorkBuddy 按插件声明准备。网络准备失败时可在页面重试；不会因此覆盖原件或删除既有项目。

文书识别与改写由本机引擎完成，原件、映射和导出保留本机。仅主动请求 AI 改规则时，才将规则和手填需求交给宿主模型，并须在工作台确认应用。映射含原值，请单独保管。

安装与业务数据分离，停用或更新不删除项目。默认数据位置：

- macOS：`~/Library/Application Support/WorkBuddy Document Redactor Beta/data/`
- Windows：`%LOCALAPPDATA%/WorkBuddy Document Redactor Beta/data/`

原引擎许可见 `engine/LICENSE`；组件声明见 `THIRD-PARTY-NOTICES.txt`。本包为测试候选，是否已上架以 WorkBuddy 插件市场的实际状态为准。
