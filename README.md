# 文书脱敏工作台 1.7.1

**1.7.1更新：** 修复含公式Excel导出及历史选项保存；同步服务版本并补充本机日志，增加文件格式检查，改善保存目录受限时的返回和重新选择。

**1.7.0更新：** 新增直接浏览并选择保存目录，识别明细逐处取消与同值处理，历史记录查看当次导出选项；修复判决姓名漏检、法院名称误遮及PDF跨行案号，并保留1.6.3的Word控件和图片描述修复。

把文书里的姓名、手机、邮箱等换成代号，或遮盖PDF中的敏感内容。您先检查，再决定导出。支持Word、PDF、TXT、Markdown、Excel，始终免费，普通处理在本机完成。

[安装与使用图文教程](https://xingchendata.com/dsh-document-redactor.html) · [下载1.7.1](https://github.com/rainbowzhu22-eng/dsh-document-redactor/releases/tag/v1.7.1)

## 选您正在用的软件

| 软件 | 怎样安装 | 装好后怎样打开 |
| --- | --- | --- |
| WorkBuddy（Mac／Windows） | 下载对应安装包并解压，双击与电脑对应的安装文件，等待完成；首次进入“专家·技能·连接器→连接器→自定义连接器”，找到document-redactor，点击“信任”；看到绿色及5/5工具已启用后使用。 | 在普通聊天说“打开文书脱敏工作台”。 |
| Kimi Work（Mac） | 下载与Codex共用的安装包并解压，双击安装；在“Work→插件→个人”安装文书脱敏工作台。 | 回到普通聊天说“打开文书脱敏工作台”。 |
| Codex（Mac桌面端） | 下载与Kimi Work共用的安装包并解压，双击安装；在Codex新建聊天。 | 说“打开文书脱敏工作台”。 |
| DSH（Mac／Windows） | 下载DSH插件TGZ，保持原样；在“插件→添加插件”粘贴文件完整位置并安装。 | 从侧栏打开“文书脱敏”。 |

不用填写Key、编辑配置或修改日常默认模型。首次安装需要联网自动准备依赖；具体支持平台与最终验证范围见发布说明。应用内与浏览器共用同一客户端的工作台，不拆成两套版本。

![真实操作示例：左右对照复核](client-integration/tutorial/assets/review.jpg)

## 安装以后，可以做什么？

- 将身份、联系方式等敏感内容换成代号，保留需要公开的内容。
- 对照原文和预览，补漏项、取消不应替换的内容。
- 逐页核对PDF，手动框选遮盖需要隐藏的区域。
- 在同一客户端沿用同案字段与代号，从历史记录接着处理。
- 使用对应映射还原Word文字。映射含原文，单独保管。

## 第一次使用

1. 点击上传框，选择文书。
2. 选择金额、日期是否隐藏，开始识别。
3. 左右核对原文和预览，滚动检查完整内容；PDF逐页看，Excel逐张工作表看。
4. 点击“导出脱敏文件”，打开实际保存的文件检查后再发出去。

**发出去的是脱敏文件。映射包含原文，不随脱敏稿外发。** 自动识别可能漏项，请结合文书检查；Excel仅支持部分常用公式，遇到不支持的公式会提示并停止导出。

图文教程使用真实虚构样本截图，包含Codex安装、打开、上传和复核步骤；截图按对应版本标明，不代表完整连续录像。WorkBuddy安装或升级后如仍打开旧页面，请正常退出客户端再打开，并检查新连接器已信任。

<details>
<summary>历史版本、来源与技术说明</summary>

## 1.4.3-dev.4 更新：Word控件与图片兼容修复

修复内容控件和VML内嵌图片引用导致的导出误拦截。图片原样保留，图内文字仍需人工核对。

[更新、卸载安装与复试说明](001-contract-desensitizer/04-dsh-plugin/docs/RELEASE-NOTES-1.4.3-dev.4.md)。

## 1.4.3-dev.2 更新：签章候选与误遮范围修复

新增 PDF 印章、照片、签名／手印及证件区域候选，并处理跨页案号片段。图像候选需要人工确认；检测失败或仅部分完成时会提示补框与复核。

修正“投资方之关联方”等正文被并入公司名、简称连接词及邻近文字被擦除的问题；粗文字框不再直接替换整段，支持通过“去定位”重新框选。感谢楼军有提供使用反馈。

[更新与验收范围](001-contract-desensitizer/04-dsh-plugin/docs/RELEASE-NOTES-1.4.3-dev.2.md)。**历史项目请重新识别，并逐页核对正文与签章后导出。**

## 1.4.2 更新：识别与 PDF 复核修复

改善特殊字符、人名、跨行公司名与简称识别，减少公司名误报；自定义日期／金额规则随保留策略处理，OCR 重复框去重，并修复缩略图、导出预览加载与左右栏滚动同步。

[更新、卸载安装与复测说明](001-contract-desensitizer/04-dsh-plugin/docs/RELEASE-NOTES-1.4.2.md)。旧用户可在插件管理页卸载旧版后添加新版，保留数据目录；请重新上传原文件为新项目复测。

## 1.4.1 更新：初始化失败 FAQ

工具未打开或初始化失败时，可直接查看“常见问题与排查”；“帮助与反馈”中也能找到同一入口。复制排查指令后，点击“返回 DSH”新建会话并粘贴，让 DSH 先只读定位失败日志，提供版本、关键错误原文及修复建议。复制不可用时支持手动复制；反馈前请遮盖个人信息，无需发送文书或映射。

[FAQ 与可复制排查指令](001-contract-desensitizer/04-dsh-plugin/docs/FAQ-INITIALIZATION.md) · [1.4.1 发布说明](001-contract-desensitizer/04-dsh-plugin/docs/RELEASE-NOTES-1.4.1.md)。本次不修改环境安装、OCR、规则或导出逻辑；1.4.0 的功能与现场验收范围继续适用。

## 1.4.0 更新

- 首次准备显示阶段，可选择下载源；失败后重试保留已安装依赖与缓存。
- 依赖清单明确 UTF-8 编码，Windows 能力检查覆盖 OCR 组件和模型。
- 可渲染的结构异常 PDF 不再因原件链接统计失败而阻断导入。
- 规则方案可以放弃，也可预览并确认回退到某次应用前的完整规则。
- PDF 可展开全部缓存 OCR 行，点击定位，并单独记录人工核对。

[发布说明](001-contract-desensitizer/04-dsh-plugin/docs/RELEASE-NOTES-1.4.0.md) · [安装与 Windows 核验步骤](001-contract-desensitizer/04-dsh-plugin/docs/INSTALLATION-1.4.0.md)。

## 它能帮你省下哪些重复操作

| 你要做的事 | 工作台怎么帮你 |
| --- | --- |
| 找出文书里的敏感信息 | 自动识别人名、证件号、联系方式、机构、地址等内容，在页面中集中核对与补充。 |
| 处理同一案件的多份文书 | 沿用同案字段与占位符，保持同一当事人在不同材料中的称呼一致。 |
| 遮盖 PDF 页面内容 | 在页面上直接框选、调整遮盖区域，处理文字、签章等需要隐藏的内容。 |
| 把脱敏后的 Word 还原 | 配合映射恢复原有字段，方便继续编辑与办理案件。 |
| 让工具适应自己的文书 | 用自然语言告诉 DSH Agent 识别需求，查看规则修改方案后应用。 |
| 接着处理以前的材料 | 从历史记录重开项目、取回原件，继续处理。 |

## 开始使用

1. 安装并打开 [DeepSeek Harness](https://deepseek.com/harness/)。
2. [下载插件安装包](https://github.com/rainbowzhu22-eng/dsh-document-redactor/releases/tag/v1.5.0-dev.7)，选择 `dsh-document-redactor-1.5.0-dev.7.tgz`。
3. 在 DSH 侧栏选择 **“插件” → “添加插件”**，填入下载文件的**完整路径**，点击安装，再按提示启用或重启。

**如何取得完整路径：**

- **Windows**：在资源管理器找到下载的 TGZ，按住 Shift 右键点击文件，选择“复制文件地址”（部分版本显示“复制为路径”）。粘贴到 DSH 输入框后，**删掉最前和最后的双引号**，保留中间的完整路径及空格。例如：`C:\Users\你的用户名\Downloads\dsh-document-redactor-1.5.0-dev.7.tgz`。
- **macOS**：在 Finder 选中文件，按 `Option + Command + C` 复制路径，再粘贴到 DSH。例如：`/Users/你的用户名/Downloads/dsh-document-redactor-1.5.0-dev.7.tgz`。

示例中的路径仅作格式参考，请使用自己电脑复制出的实际路径。TGZ 无需解压。**只填 `dsh-document-redactor-1.5.0-dev.7.tgz` 会被当作在线包名查询**，可能出现 `ERR_PNPM_INVALID_PACKAGE_NAME`；改为完整路径即可，切换镜像源不能修正路径。

如需通过终端安装，先通过应用菜单“管理 dsh 命令…”注册 `dsh` 命令，再从菜单或托盘退出 DSH，在下载目录打开终端，执行：

```sh
dsh plugin --profile desktop add "./dsh-document-redactor-1.5.0-dev.7.tgz"
```

安装并启用后，点击侧栏 **“文书脱敏” → “打开脱敏工具”**，即可进入工作台。Windows 与 macOS 使用同一份 TGZ 安装包。终端命令中的双引号用于保护路径；桌面安装输入框中请勿保留外层双引号。

## 从上传到导出，只要三步

1. **上传文书**：选择文件，按需要设置金额、日期等处理策略。
2. **核对与调整**：查看识别结果，补充字段；PDF 可直接框选遮盖。同案材料可复用字段设置。
3. **导出使用**：保存脱敏稿，用于 AI 分析、材料协作或案例整理。需要恢复 Word 内容时，使用映射还原。

识别规则想再贴合业务一些？在复核页点击 **“让 Agent 调整识别规则”**，描述需求、查看差异、应用方案，后续文书就能使用这套规则。

## 交流与反馈

使用问题、功能建议，欢迎在 [GitHub Issues](https://github.com/rainbowzhu22-eng/dsh-document-redactor/issues) 留言，或通过 [工具官网的帮助与反馈](https://xingchendata.com/dsh-document-redactor.html#community) 加入交流群。

## 来源与致谢

本项目基于 [Cece 的 cece_legal_skills](https://github.com/whatcccup/cece_legal_skills) 及 Phoeny-Xu 的协作返件开发。感谢上游作者的文书脱敏引擎与持续贡献。

**DSH 适配与维护：朱玲凤 / The Data Galaxy**。

插件源码位于 [`001-contract-desensitizer/04-dsh-plugin`](001-contract-desensitizer/04-dsh-plugin)，原工具与 SkillHub 资料继续保留在仓库中。上游与适配层采用 [MIT 许可](LICENSE)；相关来源声明见插件目录的 [NOTICE](001-contract-desensitizer/04-dsh-plugin/NOTICE)。

</details>

## 还原本工作台处理的文书

本机记录保留时，上传脱敏后的Word、TXT或Markdown会自动关联还原记录；改稿后可选择原本的本机项目，无需寻找JSON。多份不同记录不会自动猜选。换电脑或清理本机记录后，可选择另行保管的对应映射。映射含原文，不嵌入对外的脱敏文书。PDF和Excel不提供文字映射还原。
