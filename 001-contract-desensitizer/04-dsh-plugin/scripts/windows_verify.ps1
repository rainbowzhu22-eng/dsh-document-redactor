<#
.SYNOPSIS
  文书脱敏工作台 · Windows 实机验收（自动化部分）。

.DESCRIPTION
  把「Windows 能不能装依赖、能不能导入、引擎能不能跑」从人工点击变成一条命令；
  GUI 的五格式闭环仍需人工，脚本最后会打印清单。

  在**已装好插件**的机器上运行（插件数据目录已由 DSH 创建过一次）：

    powershell -ExecutionPolicy Bypass -File scripts\windows_verify.ps1 `
        -PluginDir "$env:USERPROFILE\.dsh\profiles\desktop\node_modules\dsh-document-redactor" `
        -DataRoot  "$env:USERPROFILE\.dsh\document-redactor"

  参数省略时按 DSH 默认路径推断。
#>
[CmdletBinding()]
param(
  [string]$PluginDir = "$env:USERPROFILE\.dsh\profiles\desktop\node_modules\dsh-document-redactor",
  [string]$DataRoot  = "$env:USERPROFILE\.dsh\document-redactor",
  [string]$Python    = ""
)

$ErrorActionPreference = 'Continue'
$fail = 0
function Step($name, $ok, $detail) {
  if ($ok) { Write-Host "[PASS] $name" -ForegroundColor Green }
  else { Write-Host "[FAIL] $name  $detail" -ForegroundColor Red; $script:fail++ }
}

Write-Host "== 1. 环境 =="
if (-not (Test-Path $PluginDir)) { throw "找不到插件目录：$PluginDir" }
if (-not $Python) {
  $candidates = @("$DataRoot\environment\Scripts\python.exe", "python")
  foreach ($c in $candidates) { try { & $c -c "import sys" 2>$null; $Python = $c; break } catch {} }
}
Step "Python 可执行" ($null -ne $Python) $Python
$ver = & $Python -c "import sys;print('%d.%d.%d'%sys.version_info[:3])" 2>$null
Step "Python >= 3.9" ([version]$ver -ge [version]'3.9.0') "实际 $ver"

Write-Host "== 2. 依赖与导入 =="
$core = Join-Path $PluginDir "core\scripts"
$imp = & $Python -c "import sys;sys.path.insert(0,'$($core -replace '\\','/')');import docx,pdfplumber,pypdfium2,PIL,regex,numpy,contract_sensitive_detector,contract_redactor,_vault;print('ok')" 2>&1
Step "核心依赖导入" ($imp -match 'ok') ($imp | Out-String)

$win = & $Python -c "import sys;sys.path.insert(0,'$($core -replace '\\','/')');from contract_pdf_win_ocr import _rapid_engine;_rapid_engine();print('ok')" 2>&1
Step "Windows OCR 后端可用" ($win -match 'ok') ($win | Out-String)

Write-Host "== 3. 引擎回归 =="
Push-Location $PluginDir
$env:PYTHONPATH = 'test'
$env:DS_ENGINE_VENDOR = ''
$out = & $Python -m unittest discover -s test -p '*_test.py' 2>&1 | Out-String
Remove-Item Env:\PYTHONPATH -ErrorAction SilentlyContinue
Pop-Location
Step "Python 回归全绿" ($out -match '^OK' -or $out -match 'Ran \d+ tests[\s\S]*OK') ($out -split "`n" | Select-Object -Last 12 | Out-String)

Write-Host "== 4. 仍需人工的 GUI 闭环 =="
@'
  在上一步全绿后，打开 DSH →「文书脱敏 → 打开脱敏工具」，逐项确认：
  [ ] 首次准备走完（环境检查 → 依赖安装 → 能力检查），中途失败能看到 environment.log
  [ ] Word：上传 .docx → 识别 → 脱敏 → 下载；页脚/表格/批注按预期处理
  [ ] PDF：上传文本 PDF → 逐页核对 → 导出；确认导出稿不能选中文字（无文本层）
  [ ] TXT / Markdown：识别 → 脱敏 → 映射还原回原文
  [ ] Excel：公式单元格不被改写；金额脱敏后公式仍能算出结果
  [ ] 扫描页 OCR：识别到文字并产生候选（没装 OCR 时应给出明确报错，不是静默 0 条）
  [ ] 删除项目后，会话目录里原件/脱敏稿/映射/日志都消失
'@ | Write-Host

if ($fail -eq 0) { Write-Host "`nRESULT: PASS（自动化部分）" -ForegroundColor Green; exit 0 }
Write-Host "`nRESULT: FAIL ($fail 项)" -ForegroundColor Red; exit 1
