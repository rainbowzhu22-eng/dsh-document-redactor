# 文书脱敏工作台 · WorkBuddy 自动准备接入

**2026-12-05：0.5.0-beta.2 同包三平台原生验证通过。** [当前交付入口](</Users/rainbow/Documents/ai-workflow/脱敏工具/交付文件/WorkBuddy-自动准备接入-20261205/README.md>)包含已验运行包、固定版本接入配置和三份原始结果；[validation.json](validation.json)是本轮机器可读汇总，历史失败与授权保留其中。npm及市场均未发布，真实WorkBuddy市场安装界面尚未验收。

本分支 `codex/workbuddy-zero-setup` 补齐Python自动准备、免Git npm分发、macOS／Windows启动与首次准备恢复。沿用48个逐字节未改动的dev.7引擎文件、正式导出和人工复核边界，依据见[engine-baseline.json](engine-baseline.json)。文书脱敏始终免费；旧0.4.1提审资产及用户日常配置未改。

| 原生范围 | 冷启动／重启 | 实际结果 |
| --- | --- | --- |
| macOS ARM本机 | 28秒／2秒 | 通过 |
| macOS Intel CI | 47秒／10秒 | 通过 |
| Windows x64 CI | 87秒／18秒 | 通过 |

三平台使用[CI 47516216696](https://github.com/rainbowzhu22-eng/dsh-document-redactor/actions/runs/47516216696)生成的同一TGZ，SHA-256为 `a58bcf351ae98accf709f874701f11dd7b23d07145939135c8e013b0c0845af2`，1,908,636字节。运行包冻结于提交 `1e9a46997a7401fab46badebfc33ec64c717a937`。验证环境PATH中无Git和Python；Node由测试环境提供，接入配置声明由WorkBuddy准备Node>=22.19.0。

每个平台均完成离线npm安装、MCP五工具／panel协议检查、联网自动下载和校验Python、私有虚拟环境及依赖准备、同一合成DOCX正式处理。两处邮箱替换，标题及表格保留，原件未改，导出与本机保存一致；重启后解释器缓存及项目保留，测试进程已停止。该证据属于原生MCP／服务／HTTP正式路径，尚非真实WorkBuddy GUI或市场安装验收，亦未扩大为全格式复测。模型调用为0。

## 正式路径与恢复

支持macOS arm64／x64、Windows x64；Windows ARM使用系统x64模拟，未声明原生ARM验收。最低WorkBuddy5.11.3。首次打开工作台自动下载固定Python3.12.16，核对长度和SHA-256后解包、探测，再调用原引擎准备环境；只选兼容二进制wheel，不要求Git、系统Python、Rust或C编译器。首次准备需要访问Python下载源和PyPI；下载沿用已有HTTP(S)_PROXY／NO_PROXY，不改系统代理。

准备过程提供进度和失败重试，校验失败不发布缓存；并发锁、取消和死锁恢复有定向证据。默认保留原WorkBuddy Document Redactor Beta数据目录；隔离验证使用绝对路径DOCUMENT_REDACTOR_HOME。升级按版本握手停止旧后台，保留项目、映射和导出。保留回环地址、票据、分区Cookie及来源门禁。

普通文书处理在本机进行，工具结果不包含原文及映射；主动请求AI改规则才将规则和手填需求交给宿主模型，仍须人工确认应用。本轮没有调用该模型路径。

## 生成与制品冻结

正式构建入口：`node workbuddy-mcp/marketplace/prepare.mjs <新输出目录>`。生成器核对48个引擎文件，复用已有前端并携带依赖，输出TGZ、BUILD、SHA256及connector。未生成交付ZIP。

本轮已构建并验收的TGZ不再重打包。接入文件可以通过同一生成器单独输出：

```sh
node workbuddy-mcp/marketplace/prepare.mjs --connector-only <接入目录>
```

收尾仅提取原有接入文件生成函数并增加上述入口，运行包不包含此生成器；一项受影响的正式生成检查通过，70项包内／源码摘要与BUILD一致，交付复制件摘要一致。未新增CI、冷启动或前端构建。connector固定指向 `xingchen-workbuddy-document-redactor@0.5.0-beta.2`；npm未发布前该在线地址尚不可安装。

原始证据在 `.artifacts/ci-47516216696/`，交付包内保留三平台result.json。旧beta.1及诊断产物仅作历史证据，不作为当前候选。

## 授权与历史结果

1. 首批用户原话：“确认，按上述批次验证：本机冷启动1次、CI 1次（3个job），三个平台使用同一最终包，先不发布npm或市场。”[首轮CI](https://github.com/rainbowzhu22-eng/dsh-document-redactor/actions/runs/47511199292)的ARM通过，Windows初始化超时，Intel依赖准备失败。
2. 用户批准：“确认，追加1次诊断CI，只跑Windows和Intel Mac两个job，复用原包，不重打包、不重跑ARM，也不发布npm或市场。”[诊断CI](https://github.com/rainbowzhu22-eng/dsh-document-redactor/actions/runs/47514803275)严格复用beta.1。Windows按原有120秒配置已完成MCP检查，但清理复制的node.exe时EPERM；Intel因cryptography源码编译缺cc失败。
3. 用户回复“批准完整修复验证批次”，批准CI1次（beta.2打包、Windows、Intel各1 job）＋本机ARM冷启动1次，同包验证且不发布、不调用模型。已全部通过。修复为接入层只选二进制依赖，以及Windows测试使用现有Node路径、等待后台退出和有界清理；引擎未改。

累计执行3次CI（3＋2＋3 job）、本机ARM冷启动2次；运行包本机构建1次、CI构建2次、前端构建0次。已有9项准备／门禁／生成、2项升级及1项受影响HTTP证据按未改条件复用；修复及诊断做必要定向检查，未重复引擎全量回归。

GitHub连接器读取可用，create_tree返回403 Resource not accessible by integration；用户随后明确批准切换既有Git／gh通道，已用现有Git HTTPS凭据推送验证源码。读取状态、日志和产物继续用连接器。未新登录、改凭据或发布；收尾变更保留本地，不推送触发额外CI。
