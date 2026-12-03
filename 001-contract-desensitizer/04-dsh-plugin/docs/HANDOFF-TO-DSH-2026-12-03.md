# 交接给 DSH：文书脱敏工作台插件 · 背景与下一步开发说明

> 日期：2026-12-03 · 写给将要在 DeepSeek Harness（DSH）里接手开发本插件的 AI/工程师
> 一句话任务：**把插件宿主层的开发交回你最熟的 DSH 环境，同时把 Desens Studio 端已验证的引擎修复同步进来——先勘察、给方案，确认后再动代码。**

## 一、背景：两条产品线，一支引擎

| | DSH 插件（本仓库） | Desens Studio（独立桌面版） |
|---|---|---|
| 产品名 | 文书脱敏工作台 | 脱敏工作室 |
| 当前版本 | v1.5.0-dev.4 | v1.7.1 |
| 形态 | DSH 插件（TGZ 包，service.js + Python runtime） | 独立 App（PyInstaller 打包，macOS dmg / Windows zip），另有 32 个 MCP 工具供千问办公、豆包等 AI 客户端调用 |
| 仓库 | `github.com/rainbowzhu22-eng/dsh-document-redactor`（本仓库） | `github.com/yuangaowei123-spec/desens-studio` |
| 本机路径 | `~/WorkBuddy/2026-11-27-18-22-40/dsh-document-redactor/` | `~/WorkBuddy/2026-11-27-18-22-40/desens-studio/` |
| 引擎 | 同一支检测/脱敏引擎（`01-source` 四引擎 → 插件 `runtime.py` / `rules_check.py`；DS 端 vendored 为 `engine/vendor/contract_sensitive_detector.py` + `contract_redactor.py`） | 同左 |

两者功能定位相同（本机文书脱敏、可逆占位符、mapping 还原），DS 端是后来的产品化分支。**DS 端这几个月迭代很快，插件端停在 1.5.0-dev.4，中间积了一批已在 DS 端实测验证过的缺陷修复**——这是本次交接要解决的主要差距。

## 二、为什么交给 DSH 自己开发（分工理由）

- **宿主层你最熟**：插件 TGZ 打包、生命周期、`plugin --profile desktop add`、数据目录约定、DSH 会话与面板集成、Windows 侧栏/路径这些坑，DSH 环境里可以直接复现验证。过去跨工具开发留下的尾巴（「Windows 实机复验待做」）正好由你闭环。
- **引擎层不要重写**：检测/脱敏规则是核心资产，DS 端 1.7.1 的修复都有明确判据和回归用例（见第四节）。你的工作是把**修复语义**搬过来，不是发明新规则。
- **推荐分工**：

| 层 | 负责 | 内容 |
|---|---|---|
| 宿主层 | DSH（你） | 插件壳、打包、加载、会话集成、Windows/macOS 实机验证、发版 |
| 引擎层 | 以 DS 仓库为唯一真源 | 从 `desens-studio/engine/vendor/` 同步修复；**不独立改检测规则语义**。若发现两边引擎已分叉到难以对齐，先出勘察报告（第五节）再定方案 |

## 三、DS 端 1.7.1 相对插件版的修复清单（同步目标）

按优先级排列，每条都带「怎么验证」：

1. **自定义词表候选必须真正进入检测与脱敏**（2026-12-03 实测缺陷）：此前词表候选被引擎静默丢弃，人名原样残留且漏检报告显示干净。判据：词表加「孙浩然」，识别文本 `1. 孙浩然  手机 13800138000  邮箱 sun@example.com`，候选须出现孙浩然；脱敏后文件里搜不到「孙浩然」。DS 端实现要点：引擎 `redact_file` 内部重扫只认自己扫出的候选，词表须以 `{label, values}` 形状经 `custom_terms` 参数传入引擎。
2. **「手机」等字段值标签不得被当人名**：识别 `手机 13800138000` 只出 1 条手机号候选；脱敏稿不得出现 `[人名#1手机#2]` 这类占位符套娃。DS 端实现要点：字段值标签集合（`_FIELD_VALUE_LABELS`）一票否决 + 逐对 `str.replace` 改为**单趟正则交替替换**（office 替换路径）。
3. **编号列表格式的人名**：`1. 孙浩然 手机 …` 这类行首编号 + 人名要能命中。
4. **xlsx/pptx 走「提取文本→检测」路径**：引擎不直接认这两种格式；注意金额语境补「元」后缀后，检测值必须 strip 回去再按原单元格值替换（判据见 DS `engine/server.py` 的 `_strip_office_amount_yuan` 注释）。
5. **PDF 还原回退**：PDF 脱敏稿已栅格化、占位符无法程序化换回 → 还原语义改为**直接交付原始文件**（响应带 `copied_original: true`），保证用户永远拿得回原件。插件版 PDF 本就不提供映射还原，若插件有还原入口请对齐这一语义并在 UI 说明。
6. **文件删除**：删除一个文件须把原文、脱敏稿、mapping、报告、还原源一并清掉，meta 与磁盘都无残留。
7. **上传/导出字节完整性**：multipart/导出不得用 `rstrip(b'\r\n')` 之类「聪明」剥尾——只精确剥协议附加的 2 字节，文件自带内容一个字节都不能动（曾实测原件与上传件尾字节不一致）。
8. **Windows 编码纪律**：任何子进程 stdout 一律直写 UTF-8 字节（frozen exe 被 PyInstaller 绑 GBK 代码页，宽泛 except 会把编码错误伪装成别的故障）；不要在日志/响应里用 emoji。DS 端 1.7.1 的 MCP 握手修复（`engine/mcp_server.py` 的 `_reply`）是现成参考。
9. **确认门（条件项）**：若插件存在供 DSH 会话/agent 直接调用的 HTTP 服务路径，则 AI 发起的脱敏必须过确认门——产出先落暂存区（AI 路径访问不到的位置）、响应不回路径、人复核后才落地。纯 GUI 流程不适用。
10. **同案索引去重**：按文件名登记还原索引时同名文件会互相覆盖导致错配，须以别名去重（DS 端 `_build_match_index`）。

## 四、验收基线

- 插件既有回归基线全绿：**46 项 Python / 42 项 Node**（`04-dsh-plugin/test/`），一条不许退。
- 每条同步的修复配 1 个最小回归用例（判据见第三节），进基线。
- 素材与金标准：DS 仓库 `docs/` 里的《Windows 版测试手册》附件 `脱敏测试素材包_v1.zip`（含 `make_fixtures.py` 与 `10_校验值清单.txt`），素材全部虚构、可复用；脱敏后回扫真值 0 命中、还原逐字一致是底线。
- Windows 实机验证由你在 DSH 环境闭环（历史上一直缺这一环）。

## 五、先勘察、再动手（第一轮交付物）

动代码之前，先交一份**勘察报告**，回答三个问题：

1. **分叉程度**：插件 `runtime.py` / `rules_check.py` 与 DS `engine/vendor/*.py` 逐文件 diff，列出哪些第三节修复可以直接搬文件、哪些因结构不同需要语义移植。
2. **方案选择**：A）逐条同步修复语义（保守，回归风险小）；B）整体替换插件 Python 端为 DS 引擎（彻底对齐，但要重新接插件壳与 OCR/Excel 等插件特有能力——RapidOCR、Vision OCR、Excel 公式保留是插件端独有的，DS 端没有）。给出推荐与代价。
3. **版本与发版计划**：建议的下一个插件版本号、发版物清单（对齐仓库既有 RELEASE-NOTES 格式与 RELEASE-CHECKLIST）。

报告确认后再进入实现。

## 六、红线（不可协商）

- **100% 离线**：文书处理不联网、不调云端大模型；仅首次依赖安装联网。服务只绑 `127.0.0.1`。
- **mapping 等同原件**：含全部原始敏感信息，绝不能随脱敏件外发；任何新功能不得把 mapping 内容回传给云端。
- **测试只用虚构数据**：不拿真实合同/客户名单做开发或回归。
- **不修改 DS 端检测规则语义**：引擎层同步以 `desens-studio` 仓库为准；发现规则可疑先反馈，不自行「优化」。
- **插件源码不外改**：沿用仓库既有约定（SkillHub 安装说明里「不要修改技能里的源码」）。

## 七、资料指针

| 资料 | 位置 |
|---|---|
| 插件源码与文档 | 本仓库 `001-contract-desensitizer/04-dsh-plugin/`（README 含安装、FAQ、各版本 RELEASE-NOTES） |
| DS 引擎（唯一真源） | `~/WorkBuddy/2026-11-27-18-22-40/desens-studio/engine/vendor/`（GitHub：`yuangaowei123-spec/desens-studio`） |
| DS 修复的判据注释 | `desens-studio/engine/server.py` 内 `🔴` 标注块（词表、金额 strip、确认门、PDF 回退、multipart 等都有成因注释） |
| 测试素材 | DS 仓库 `docs/` 测试手册附件，或跑 `make_fixtures.py` 重新生成 |
| DS 端 MCP 工具清单（32 个，了解能力边界用） | `desens-studio/engine/mcp_server.py` 的 `TOOLS` |
| 官网接入说明（插件之外的接入方式） | `https://desens.pawpact.cn/connect.html` |

## 八、需要克拉先定的（决策清单，不由 AI 代拍）

1. 插件端下一版走「语义同步」还是「整体换引擎」（等勘察报告后再定）。
2. 插件与 DS 端功能差异要不要保留（如插件独有：扫描 PDF OCR、Excel 公式保留、印章候选——DS 端没有，反之 DS 端的确认门/文件删除插件也未必都要）。
3. 两条产品线长期关系：并行维护各自发版，还是插件端只跟随 DS 引擎做薄适配。
