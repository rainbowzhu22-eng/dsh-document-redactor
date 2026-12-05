@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"
if not defined WORKBUDDY_REDACTOR_INSTALL_BASE set "WORKBUDDY_REDACTOR_INSTALL_BASE=%LOCALAPPDATA%\WorkBuddy Document Redactor Beta"
if "%WORKBUDDY_REDACTOR_FORCE_MANAGED%"=="1" goto managed
for /f "delims=" %%N in ('where node.exe 2^>nul') do (
 "%%N" -e "let v=process.versions.node.split('.').map(Number);process.exit(v[0]>22||v[0]===22&&v[1]>=19?0:1)" >nul 2>nul
 if not errorlevel 1 (
  set "REDACTOR_NODE=%%N"
  goto run
 )
)
:managed
set "REDACTOR_NODE_HOME=%WORKBUDDY_REDACTOR_INSTALL_BASE%\runtimes\node-__NODE_VERSION__-x64"
set "REDACTOR_NODE=%REDACTOR_NODE_HOME%\node.exe"
if exist "%REDACTOR_NODE%" (
 "%REDACTOR_NODE%" -e "process.exit(process.versions.node==='__NODE_VERSION__'?0:1)" >nul 2>nul
 if not errorlevel 1 goto run
 echo 已有运行环境异常，已保留，请联系维护者。
 goto failed
)
set "REDACTOR_STAGE=%WORKBUDDY_REDACTOR_INSTALL_BASE%\runtimes\.node-%RANDOM%-%RANDOM%"
mkdir "%REDACTOR_STAGE%" || goto failed
echo 首次安装：正在自动准备运行环境，请稍候…
curl.exe --fail --location --retry 1 --connect-timeout 20 --max-time 600 --output "%REDACTOR_STAGE%\node.zip" "https://nodejs.org/dist/v__NODE_VERSION__/node-v__NODE_VERSION__-win-x64.zip" || goto cleanupfailed
certutil.exe -hashfile "%REDACTOR_STAGE%\node.zip" SHA256 | findstr.exe /i /x /c:"__NODE_WIN_SHA__" >nul
if errorlevel 1 (
 echo 运行环境校验失败。
 goto cleanupfailed
)
"%SystemRoot%\System32\tar.exe" -xf "%REDACTOR_STAGE%\node.zip" -C "%REDACTOR_STAGE%" || goto cleanupfailed
if exist "%REDACTOR_NODE_HOME%" goto cleanupfailed
move "%REDACTOR_STAGE%\node-v__NODE_VERSION__-win-x64" "%REDACTOR_NODE_HOME%" >nul || goto cleanupfailed
rmdir /s /q "%REDACTOR_STAGE%"
:run
"%REDACTOR_NODE%" "%~dp0install.mjs" --base "%WORKBUDDY_REDACTOR_INSTALL_BASE%" %*
if errorlevel 1 goto failed
if not "%WORKBUDDY_REDACTOR_NONINTERACTIVE%"=="1" pause
exit /b 0
:cleanupfailed
if defined REDACTOR_STAGE rmdir /s /q "%REDACTOR_STAGE%"
:failed
echo 安装尚未完成，请检查网络后再次双击安装；已准备的环境会保留。
if not "%WORKBUDDY_REDACTOR_NONINTERACTIVE%"=="1" pause
exit /b 1
