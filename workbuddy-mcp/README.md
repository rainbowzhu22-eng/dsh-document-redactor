# 文书脱敏工作台 · WorkBuddy 自动准备接入

本分支将既有MCP适配与dev.7引擎组合为固定版本运行包。文书脱敏始终免费；原件、原值、映射和导出保留本机。主动请求AI改规则时，仅将规则及手填需求交给宿主模型，仍须人工确认应用。

本轮修改：Python解释器自动准备、免Git的固定版本npm分发、双平台启动和首次准备恢复。沿用：48个dev.7引擎文件、正式导出、既有工作区及人工复核边界。依据为当前用户批准和项目《WorkBuddy插件模式研究》第6部分。

当前为0.5.0-beta.1开发候选，尚未发布npm或市场，也未替换0.4.1提审资产。已获授权：一个新worktree及本次实现；默认一个不超过10项定向检查组。全新环境联网集成、Windows CI、额外全量检查和发布另按具体批次批准。

支持目标为macOS arm64/x64与Windows x64；Windows ARM使用x64环境的系统模拟能力，尚无原生ARM承诺。最低WorkBuddy5.11.3；宿主准备Node>=22.19.0。首次打开联网下载固定Python3.12.16并校验SHA-256，随后复用原引擎创建私有虚拟环境和安装依赖。之后复用缓存，不改系统Python、Git或宿主安装目录。下载遵循已有HTTP(S)_PROXY/NO_PROXY环境变量，不修改系统代理。

生成入口：

```sh
npm ci --ignore-scripts --no-audit --no-fund --prefix workbuddy-mcp
node --test workbuddy-mcp/test/setup.test.mjs
node workbuddy-mcp/marketplace/prepare.mjs
```

生成物位于 `workbuddy-mcp/.artifacts/0.5.0-beta.1/`：运行TGZ、SHA256、BUILD记录及connector目录。生成器核对48个共享引擎文件并打入同一运行包；依赖打包在内，无Git依赖。已验前端直接复用，未重新编译。未经用户明确要求不生成ZIP。

connector的mcp.json使用固定 `xingchen-workbuddy-document-redactor@0.5.0-beta.1`。必须先完成该版本npm发布与平台配置校验，方可供市场安装；本地生成配置不等于已可在线安装。正式接入无需朋友包的手动注册脚本。

首次打开原生工作区会自动准备；进度和重试均在本机页面。`node <解包目录>/adapter/marketplace-mcp.mjs --prepare` 与界面共用正式准备路径，供原生集成核验使用。停用或升级不删除独立数据目录；再次启用可复用已保存项目和运行环境。

默认沿用现有WorkBuddy Document Redactor Beta数据目录；明确隔离时可给进程设置绝对路径DOCUMENT_REDACTOR_HOME。服务仅监听回环地址，保留票据、分区Cookie与来源门禁。测试必须使用独立数据目录，不能覆盖日常安装或原件。

验证状态、批准批次与交付边界在本README持续更新；不以模拟下载、协议检查替代真实冷启动、宿主界面或Windows实测。

已完成的定向验证：9项Python引导／恢复／来源门禁／正式打包路径检查通过；首个TGZ在无Git、无Python的PATH中以npm离线安装，5工具与panel声明通过。首次smoke因测试PATH遗漏/bin/sh超时，修正测试环境后同一原包通过；不是产品修补，也未重打包。首次联网冷启动与双平台原生DOCX集成尚待批次批准。

本机运行包构建1次；TGZ SHA-256为8aae63755bf4bb320de0f8bc71da5b83355f93b955000c783ec2d4f9b5da64bd，1,909,104字节，含48个未改动引擎文件。

升级处理追加：旧版常驻后台先经其私有控制器停止，再核对未变化的PID／来源／所有者票据，仅定向终止该后台并启动新版本，保留原数据。2项升级定向与1项受影响HTTP检查通过；无关9项中的其他8项沿用原通过证据。

注意：上述首次TGZ随后新增了升级后台修复，现标为旧候选，不能替代最终源码验收。批准批次中的CI将从冻结源码只构建一次，Windows、macOS Intel和本机ARM均使用该同一包；不额外重复本地打包。原包保留作证据。当前汇总记录见validation.json。npm只读账号检查返回ENEEDAUTH，后续实际发布需要用户手动登录；未发起登录或更改凭据。

待批准的集成批次已提出：CI一次（打包1 job、Windows x64和macOS Intel各1 job），从该同一最终TGZ完成自动准备、合成DOCX正式导出和重启复用；本机ARM使用CI同包再验证1次。全部不调用模型、不发布npm／市场。当前尚未获得确认，不执行依赖这项批准的操作。

## 2026-12-05 本批批准

用户原话：“确认，按上述批次验证：本机冷启动1次、CI 1次（3个job），三个平台使用同一最终包，先不发布npm或市场。”本批允许推送候选分支供1次CI使用，CI打包1 job、Windows x64与macOS Intel各1 job；取得CI同包后本机ARM冷启动1次。不调用模型，不发布npm／市场，不扩张全量回归或追加CI。

本批推送准备：连接器读取成功，但create_tree返回403 Resource not accessible by integration。尚未推送、未启动CI；按全局AGENTS第8节，已请求改用本机既有Git／gh凭据的明确授权，未重新登录或修改凭据。
