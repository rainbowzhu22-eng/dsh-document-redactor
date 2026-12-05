# 文书脱敏工作台 · WorkBuddy 自动准备接入

当前源码位于独立worktree，分支 `codex/workbuddy-zero-setup`。本轮补齐Python自动准备、免Git固定npm分发、双平台启动和首次准备恢复；沿用48个未改动的dev.7引擎文件、正式导出与人工复核边界。文书脱敏始终免费。唯一机器汇总见[validation.json](validation.json)。

**2026-12-05状态：0.5.0-beta.1的ARM闭环通过；追加诊断已定位Windows测试清理问题和Intel依赖源码编译问题。0.5.0-beta.2源码已修复，未构建／复验；尚未达到三平台安装即用验收。** npm及市场均未发布，旧0.4.1提审资产、日常安装和配置未改。

已执行[CI 47511199292](https://github.com/rainbowzhu22-eng/dsh-document-redactor/actions/runs/47511199292)，源码提交 `c9322aefbe1dcca811855bfa3567bfb2663141e0`，1次CI、3个job；本机ARM冷启动1次。三个平台使用同一TGZ，SHA-256：`7268c9c6ac2251624b7a3152f202a07c5884696c0e0283bca55e64a9c2c67554`，1,910,538字节，版本0.5.0-beta.1。

| 范围 | 实际结果 |
| --- | --- |
| CI打包 | 成功；固定npm运行包，内含共享引擎和依赖，免Git |
| macOS ARM本机原生服务 | 冷启动37秒，Python自动下载／校验和处理依赖安装通过；合成DOCX两处邮箱移除，标题、表格与原件保留；正式导出与本机保存一致；重启2秒，缓存及项目复用通过 |
| macOS Intel CI | 离线安装和MCP通过；Python下载、展开、校验通过；处理依赖准备失败，错误ENVIRONMENT_FAILED，尚未完成DOCX |
| Windows x64 CI | 首次20秒测试超时；追加诊断按原有120秒配置后安装、5工具和panel均通过，测试清理复制的node.exe时EPERM导致job失败，未进入Python准备及DOCX |
| WorkBuddy宿主界面 | 本批是原生MCP／服务／HTTP正式导出检查，不是真实WorkBuddy GUI验收 |

产物与原始结果在 `.artifacts/ci-47511199292/`：`runtime/`保存CI原包、BUILD和SHA256；`macos-arm64/`保存结果与合成DOCX输入／导出；`macos-intel/result.json`保留失败结果。所有测试进程已定向停止，无模型调用。原件SHA-256为 `d12138cb6a98c801e9d4ff9b37426fbdd3d2449c2e16f940a2da212ed07955e8`。

## 授权批次

用户原话：“确认，按上述批次验证：本机冷启动1次、CI 1次（3个job），三个平台使用同一最终包，先不发布npm或市场。”该批已用完，未自动追加CI。

连接器读取正常，create_tree返回403 Resource not accessible by integration。用户随后对切换既有Git／gh通道请求回复“确认”；已用现有Git HTTPS凭据推送候选。没有重新登录或修改凭据。读取状态、日志和下载产物继续使用GitHub连接器。

## 追加诊断及修复候选

用户已批准的[诊断CI 47514803275](https://github.com/rainbowzhu22-eng/dsh-document-redactor/actions/runs/47514803275)已执行：Windows与Intel各1 job，严格复用原TGZ，无重打包、无ARM重跑。诊断源码提交3864798e478a09668d987d0416946d1c94f6bb22。

- Windows打印了安装／5工具／panel通过结果；job因清理复制的only-node/node.exe产生EPERM而失败。原20秒初始化检查比已声明的120秒短，已对齐；不再将首次超时直接认作产品启动失败。
- Intel的完整日志表明cryptography选择了源码包，maturin调用Rust构建时找不到cc。Python解释器自动准备本身通过。原依赖范围未要求只能使用wheel，新机器因而意外进入编译流程。

0.5.0-beta.2源码修复：

1. 在接入层设置PIP_ONLY_BINARY=:all:、PIP_NO_BINARY=:none:，只选择可兼容预编译包，不自动构建／安装Rust或C工具链。调用的48个引擎文件保持不变。官方PyPI当前cryptography51.0.1没有Mac Intel wheel，较早版本仍有universal2 wheel；让pip按相同需求范围选择可兼容二进制，不擅自安装编译器。
2. Windows测试PATH使用已有的Node目录与System32，不复制Node.exe；Git／Python不可用断言保留。清理等待本任务后台退出，并对临时文件移除作有界恢复。这是测试修正，不能计作Windows业务闭环通过。
3. CI文件名从package.json读取；诊断旧包名从原CI记录读取；MCP版本断言以TGZ相邻BUILD.json为准，防止源码版本变化误判原包。

失败日志留存与遮蔽检查通过；新环境策略在含冲突PIP设置的负向输入下通过定向检查。当前未构建beta.2，也未启动新的CI或ARM冷启动。原ARM通过仅属于beta.1，不能冒充beta.2同包通过。

下一最低完整验证为CI1次（构建1 job、Windows及Intel各1 job）＋本机ARM冷启动1次，全用该次生成的同一beta.2包；不跑引擎全量、不调用模型、不发布。该批尚待用户明确批准。

## 正式生成与运行

```sh
npm ci --ignore-scripts --no-audit --no-fund --prefix workbuddy-mcp
node --test workbuddy-mcp/test/setup.test.mjs
node workbuddy-mcp/marketplace/prepare.mjs
```

生成器核对48个共享引擎文件；已有前端直接复用，未重新编译。生成物为运行TGZ、SHA256、BUILD及connector目录。未获明确ZIP要求时不生成ZIP。最初本机TGZ `8aae63755bf4bb320de0f8bc71da5b83355f93b955000c783ec2d4f9b5da64bd` 已标记历史候选，不能代替本次CI包。

支持目标：macOS arm64／x64、Windows x64；Windows ARM使用系统x64模拟，尚无原生ARM承诺。最低WorkBuddy5.11.3；宿主准备Node>=22.19.0。首次打开自动下载固定Python3.12.16并校验SHA-256，随后调用原引擎创建私有虚拟环境并安装处理依赖；缓存、并发锁、取消、重试和升级保留数据。下载沿用现有HTTP(S)_PROXY／NO_PROXY，不改系统代理、Python或Git。

默认保留原WorkBuddy Document Redactor Beta数据目录；隔离验证设置绝对路径DOCUMENT_REDACTOR_HOME。后台版本不同时先经原私有控制器停止，再核对未变的PID、来源及所有者票据，仅定向停止原后台。停用／升级不删除项目、映射或导出。

普通文书处理在本机进行，工具结果不包含原文及映射。主动请求AI改规则才将规则和手填需求交给宿主模型，仍须人工确认应用。保留回环地址、票据、分区Cookie和来源门禁。

历史定向证据：9项准备／恢复／访问门禁／正式生成检查通过；首个TGZ无Git／Python离线安装及5工具、panel通过（首次测试PATH漏留系统shell，修正测试环境后同一原包通过）；2项升级及1项受影响HTTP检查通过。未改变的引擎与检查条件继续复用，不重复全量。

connector固定为 `xingchen-workbuddy-document-redactor@0.5.0-beta.1`，只有完成npm发布及平台校验后才可在线安装。目前npm未登录、未发布；本批明确不发布npm或市场。

## 2026-12-05 两平台诊断追加授权

用户原话：“确认，追加1次诊断CI，只跑Windows和Intel Mac两个job，复用原包，不重打包、不重跑ARM，也不发布npm或市场。”本批限诊断CI1次、Windows与Intel Mac各1 job，使用首批同一SHA-256运行包，不增加构建或本机冷启动。沿用已批准的本机既有Git通道推送诊断分支，读取状态与日志仍用连接器。

## beta.2完整修复验证授权

2026-12-05用户回复“批准完整修复验证批次”，批准已说明的CI1次（beta.2打包1 job、Windows与Intel各1 job）＋本机ARM冷启动1次，三个平台使用同一最终包。不调用模型，不发布npm或市场。旧beta.1记录保留，不替代本批结果。
