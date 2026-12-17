@echo off
rem 一键启动本地 UI Agent 测试
rem 用法: run_test.cmd PERSONA APP_ID [APK路径] [MAX_TURNS]
rem 示例: run_test.cmd xlink_smoke com.comm.xlink E:\apk\XLink.apk 25
rem 说明: 不传 APK路径时使用当前目录 app.apk；不传 MAX_TURNS 时默认 400

if "%~1"=="" goto usage
if "%~2"=="" goto usage
set "PERSONA=%~1"
set "APP_ID=%~2"
set "APK=%~3"
if "%APK%"=="" set "APK=app.apk"
set "MAX_TURNS=%~4"
if "%MAX_TURNS%"=="" set "MAX_TURNS=400"

pushd "%~dp0"
if not exist "%APK%" (
  echo 找不到APK: %APK%
  popd
  exit /b 1
)
if /I not "%APK%"=="app.apk" copy /Y "%APK%" "app.apk" >nul

call "%~dp0setup_env.cmd"
if errorlevel 1 (
  popd
  exit /b 1
)

if not exist "results" mkdir "results"
if exist "results\%PERSONA%" rmdir /s /q "results\%PERSONA%"
mkdir "results\%PERSONA%"

set "DEVICE=APE403 real phone"
set "LOCALE=en-US"
set "FONT_SCALE=1.0"
set "THEME=dark"
set "INCREASE_CONTRAST=false"
set "MAP=none"
set "RECORD_VIDEO=false"
set "GEO=25.03,102.71"
set "BRIEF=AGENT_BRIEF.md"
set "FORCE_PROMPT_CACHING_5M=1"

echo 开始测试 PERSONA=%PERSONA% APP_ID=%APP_ID% MAX_TURNS=%MAX_TURNS%
echo 日志文件: results\%PERSONA%\local-run.log
E:\Git\Git\bin\bash.exe scripts\android\run_agent.sh > "results\%PERSONA%\local-run.log" 2>&1
set "RC=%ERRORLEVEL%"
echo 测试结束 exit=%RC%
type "results\%PERSONA%\local-run.log"
popd
exit /b %RC%

:usage
echo 用法: run_test.cmd PERSONA APP_ID [APK路径] [MAX_TURNS]
echo 示例: run_test.cmd xlink_smoke com.comm.xlink E:\apk\XLink.apk 25
exit /b 1
