# Windows 排错对照表

上机验收时按这张表对号，比来回描述现象快。所有路径都以默认数据目录为基准：

```
%USERPROFILE%\.dsh\document-redactor\        ← DSH_HOME 默认 ~/.dsh
```

可用环境变量 `DSH_REDACTOR_DATA_DIR` 改写；`DSH_REDACTOR_PYTHON` 可指定 Python 可执行文件。

## 一、先看三样东西

| 现象 | 看哪里 | 说明 |
|---|---|---|
| 首次准备失败 | `环境目录\environment.log` | 准备过程全部追加在这里，含 pip 输出 |
| 工具打不开 / 闪退 | `环境目录\service.log` | 本机服务进程的 stdout/stderr |
| 依赖装完仍报失败 | 页面上的「失败步骤」文案 | 会区分环境检查 / Python 准备 / 依赖安装 / 能力检查 |

准备阶段整体上限 **20 分钟**（`runtime.js` 里 1_200_000 ms），到点会停，可以换源重试。

## 二、准备阶段

| 症状 | 原因 | 处理 |
|---|---|---|
| `环境检查` 就失败 | 没找到 Python ≥ 3.9 | 装 Python 3.9+ 并确保 `python` 在 PATH；或设 `DSH_REDACTOR_PYTHON` 指向具体 exe |
| 下载依赖超时 / 卡住 | PyPI 直连慢 | 准备页把下载源切「清华 TUNA」后重试；不要清空环境重来，pip 缓存会复用 |
| 企业代理/防火墙拦 | 只放行过白名单 | 给 `python.exe` 与 pip 进程放行 HTTPS |
| 杀软报毒或拦截 | PyInstaller/venv 生成物常见误报 | Defender 里加排除项；本次包内没有 exe，只有 .py 与库 |
| 磁盘不够 | 依赖约 200 MB（含 OCR） | 至少留 1 GB |
| `ENVIRONMENT_VALIDATION_FAILED` | 装完但导入检查不过 | 看 environment.log 里最后几条 `import` 报错；多半是某个 wheel 装歪，删 `环境目录` 重试 |
| 路径太长 / 含中文 | Windows 260 字符上限、编码 | 把 DSH 数据目录放在短路径下（如 `D:\dsh`），用 `DSH_REDACTOR_DATA_DIR` 指过去 |

## 三、OCR（Windows 独有）

插件在两个平台上用的是**不同的 OCR 后端**：macOS 用自带的 `pdf_vision_ocr`（Apple Vision），Windows 先走 RapidOCR（wheel 自带中英模型，离线可用），RapidOCR 导入失败才退回 WinRT 系统 OCR。所以正常情况下不需要装语言包；只有 RapidOCR 用不了时才会碰 WinRT 那条路。

| 报错 | 含义 | 处理 |
|---|---|---|
| `Windows 缺少本机 OCR 语言包` | 已退回 WinRT，但系统没有中文 OCR 语言包 | 设置 → 时间和语言 → 语言 → 添加中文（含 OCR 组件）；或修好 RapidOCR（看 environment.log 里的 import 报错） |
| `当前系统没有本机 OCR；可手工框选` | 两个后端都不可用 | 仍可手工框选脱敏；把该提示连版本号一起回报 |
| 扫描页识别出 0 条 | 可能是 OCR 未生效，也可能是页面确实没敏感信息 | 先看「逐行核对本页 OCR 文字」是否有文本；有文本但 0 候选属正常 |

## 四、安装插件本身

| 报错 | 原因 | 处理 |
|---|---|---|
| `ERR_PNPM_INVALID_PACKAGE_NAME` | 只填了文件名，被当成在线包名 | 填**完整路径**（Shift+右键「复制文件地址」），并删掉最外层双引号 |
| 提示路径不存在 | 引号或空格 | 见上；路径里的空格要保留，引号要去掉 |
| 装完侧栏没有「文书脱敏」 | 未启用 / 未重启 | 「插件」页确认开关打开，重启 DSH |

## 五、导出与还原的错误码

页面会显示失败步骤与建议，定位到位置时还会给出 Word 部件/序号、PDF 页码或 Excel 单元格。

| 码 | 含义 |
|---|---|
| `EXPORT_SESSION_EXPIRED` | 会话已过期（服务重启或旧链接）——重新上传 |
| `EXPORT_SELECTION_INVALID` / `EXPORT_SELECTION_STALE` | 勾选状态与当前识别结果不一致——重新识别后再导出 |
| `EXPORT_NO_REPLACEMENTS_ACK_REQUIRED` | 没有任何替换项，需要明确确认才能导出 |
| `EXPORT_REQUEST_TOO_LARGE` | 上传超过 100 MB 上限（服务端 `MAX_UPLOAD_BYTES`） |
| `EXPORT_DOWNLOAD_MISSING` | 下载时文件已不在——回历史项目重新导出 |
| `EXPORT_READ_FAILED` | 读取源文件失败（被占用/权限）——关闭其它程序占用后重试 |

## 六、这些不是缺陷（别当 bug 报）

1. **PDF 导出稿选不中文字**——设计如此：命中页栅格化以清除文本层。
2. **PDF 不能从脱敏稿还原**——栅格化不可逆；还原请用 docx 源，或从项目里取回原始 PDF。
3. **四段版本号被当 IP**——IP 默认纳入识别后的已知取舍，复核页可单条取消。
4. **还原稿末尾换行与原件差一个**——引擎既有行为，正文逐字一致。
5. **服务端口每次不同**——绑定 `127.0.0.1` 且用随机端口，不会与其它程序抢端口。

## 七、回报什么

1. `windows_verify.ps1` 的完整输出（含 `[FAIL]` 行）；
2. 若准备失败：`environment.log` 里错误附近 40 行；
3. 若服务起不来：`service.log` 最后 40 行；
4. 版本号（插件页面显示的版本）+ Windows 版本号。
