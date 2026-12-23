@echo off
chcp 936 >nul
setlocal EnableExtensions
rem 一键运行 Android UI 自动测试（用例测试 / 新用户探索 / 失败重测）
rem 用法:
rem   run_test.cmd                                      交互菜单
rem   run_test.cmd cases <用例文件> [APK路径] [每条轮数]
rem   run_test.cmd new   [APK路径] [最大轮数]
rem   run_test.cmd retest <上次结果目录> [APK路径] [每条轮数]  （只重测上次未通过用例）
rem 可选: set NO_CONFIRM=1 跳过确认  set VERIFY=0 关闭失败用例复核
rem       set CASE_TURNS=60 CLEAN_BETWEEN=1 THEME=light LOCALE=zh-CN 等
rem 双机: 同时接两台手机时默认第一台为主设备、第二台为对端(自动点接受);
rem       需指定时 set MAIN_SERIAL=主设备序列号  set PEER_SERIAL=对端序列号
rem 示例: run_test.cmd cases 用例.xlsx E:\apk\XLink.apk 60
rem       run_test.cmd new E:\apk\XLink.apk 150

if "%~1"=="" goto menu
if /I "%~1"=="cases" goto parse_cases
if /I "%~1"=="new" goto parse_new
if /I "%~1"=="retest" goto parse_retest
goto usage

:menu
echo ============================================================
echo            Android UI 自动测试
echo ============================================================
echo   1. 按测试用例测试（导入用例文件，逐条执行并校验证据）
echo   2. 新用户探索测试（只给 APK，盲测用例以外的问题）
echo   3. 重测上次未通过的用例（输入上次 results\cases_xxx 目录）
echo   0. 退出
echo.
set "CHOICE="
set /p "CHOICE=请选择 [1/2/3/0]: "
if "%CHOICE%"=="1" goto menu_cases
if "%CHOICE%"=="2" goto menu_new
if "%CHOICE%"=="3" goto menu_retest
if "%CHOICE%"=="0" exit /b 0
goto menu

:menu_cases
set "TCFILE="
set /p "TCFILE=测试用例文件路径 (.xlsx/.csv/.md): "
if "%TCFILE%"=="" goto menu
set "TCFILE=%TCFILE:"=%"
for %%I in ("%TCFILE%") do set "TCFILE_ABS=%%~fI"
set "APK_ARG="
set /p "APK_ARG=APK 路径 (直接回车使用当前目录 app.apk): "
if defined APK_ARG set "APK_ARG=%APK_ARG:"=%"
set "CASE_TURNS="
set /p "CASE_TURNS=每条用例最大轮数 (直接回车默认 60): "
set "MODE=cases"
goto run_common

:menu_new
set "APK_ARG="
set /p "APK_ARG=APK 路径 (直接回车使用当前目录 app.apk): "
if defined APK_ARG set "APK_ARG=%APK_ARG:"=%"
set "MAX_TURNS="
set /p "MAX_TURNS=最大轮数 (直接回车默认 150): "
set "MODE=new"
goto run_common

:menu_retest
set "PREV_RUN="
set /p "PREV_RUN=上次结果目录 (如 results\cases_20261223_094447): "
if "%PREV_RUN%"=="" goto menu
set "PREV_RUN=%PREV_RUN:"=%"
for %%I in ("%PREV_RUN%") do set "PREV_RUN_ABS=%%~fI"
set "APK_ARG="
set /p "APK_ARG=APK 路径 (直接回车使用当前目录 app.apk): "
if defined APK_ARG set "APK_ARG=%APK_ARG:"=%"
set "CASE_TURNS="
set /p "CASE_TURNS=每条用例最大轮数 (直接回车默认 60): "
set "MODE=retest"
goto run_common

:parse_cases
set "MODE=cases"
set "TCFILE=%~2"
set "APK_ARG=%~3"
set "CASE_TURNS=%~4"
if "%TCFILE%"=="" goto usage_cases
for %%I in ("%TCFILE%") do set "TCFILE_ABS=%%~fI"
if not "%APK_ARG%"=="" (
  echo %APK_ARG%| findstr /R "^[0-9][0-9]*$" >nul
  if not errorlevel 1 (
    set "CASE_TURNS=%APK_ARG%"
    set "APK_ARG=app.apk"
  )
)
goto run_common

:parse_retest
set "MODE=retest"
set "PREV_RUN=%~2"
set "APK_ARG=%~3"
set "CASE_TURNS=%~4"
if "%PREV_RUN%"=="" goto usage_retest
for %%I in ("%PREV_RUN%") do set "PREV_RUN_ABS=%%~fI"
if not "%APK_ARG%"=="" (
  echo %APK_ARG%| findstr /R "^[0-9][0-9]*$" >nul
  if not errorlevel 1 (
    set "CASE_TURNS=%APK_ARG%"
    set "APK_ARG=app.apk"
  )
)
goto run_common

:parse_new
set "MODE=new"
set "APK_ARG=%~2"
set "MAX_TURNS=%~3"
if "%APK_ARG%"=="" set "APK_ARG=app.apk"
if "%MAX_TURNS%"=="" set "MAX_TURNS=150"
goto run_common

:run_common
if defined APK_ARG if /I not "%APK_ARG%"=="app.apk" for %%I in ("%APK_ARG%") do set "APK_ARG=%%~fI"
pushd "%~dp0"
set "APK=%APK_ARG%"
if not defined APK set "APK=app.apk"
if not exist "%APK%" (
  echo [预检] 找不到 APK: %APK%
  popd
  exit /b 1
)
if /I not "%APK%"=="app.apk" copy /Y "%APK%" "app.apk" >nul
call "%~dp0setup_env.cmd"
if errorlevel 1 (
  popd
  exit /b 1
)
if not defined DEVICE set "DEVICE=APE403 real phone"
if not defined LOCALE set "LOCALE=en-US"
if not defined FONT_SCALE set "FONT_SCALE=1.0"
if not defined THEME set "THEME=dark"
if not defined INCREASE_CONTRAST set "INCREASE_CONTRAST=false"
if not defined MAP set "MAP=none"
if not defined RECORD_VIDEO set "RECORD_VIDEO=false"
if not defined GEO set "GEO=25.03,102.71"
if not defined FORCE_PROMPT_CACHING_5M set "FORCE_PROMPT_CACHING_5M=1"
if not defined API_TIMEOUT_MS set "API_TIMEOUT_MS=180000"

adb devices | findstr /R /C:"device$" >nul
if errorlevel 1 (
  echo [预检] 未检测到已授权的 USB 设备:
  adb devices
  popd
  exit /b 1
)

for /f %%i in ('python -c "import time;print(time.strftime('%%Y%%m%%d_%%H%%M%%S'))"') do set "TS=%%i"

if /I "%MODE%"=="cases" goto prep_cases
if /I "%MODE%"=="new" goto prep_new
if /I "%MODE%"=="retest" goto prep_retest
goto usage

:prep_cases
if not exist "%TCFILE_ABS%" (
  echo [预检] 找不到用例文件: %TCFILE_ABS%
  popd
  exit /b 1
)
if not defined CASE_TURNS set "CASE_TURNS=60"
if not defined VERIFY set "VERIFY=1"
set "PERSONA=cases_%TS%"
set "RUN_DIR=results\%PERSONA%"
if exist "%RUN_DIR%" rmdir /s /q "%RUN_DIR%"
mkdir "%RUN_DIR%"
echo [预检] 正在导入用例...
python scripts\cases\import_cases.py "%TCFILE_ABS%" -o "%RUN_DIR%\cases.json"
if errorlevel 1 (
  echo [预检] 用例导入失败
  popd
  exit /b 1
)
set "APP_ID="
for /f %%i in ('python scripts\run_prepare.py "app.apk" --out "%RUN_DIR%" --mode cases --label "%PERSONA%" --input "%TCFILE_ABS%" --print-appid') do set "APP_ID=%%i"
if not defined APP_ID (
  echo [预检] 无法读取 APK 信息或手机未连接，已停止
  popd
  exit /b 1
)
call :confirm "按用例执行: %PERSONA%  包名=%APP_ID%  每条最多 %CASE_TURNS% 轮"
if errorlevel 1 (
  popd
  exit /b 0
)
goto run_agent

:prep_retest
if not exist "%PREV_RUN_ABS%\cases.json" (
  echo [预检] 上次结果目录缺少 cases.json: %PREV_RUN_ABS%
  popd
  exit /b 1
)
if not defined CASE_TURNS set "CASE_TURNS=60"
if not defined VERIFY set "VERIFY=1"
set "PERSONA=retest_%TS%"
set "RUN_DIR=results\%PERSONA%"
if exist "%RUN_DIR%" rmdir /s /q "%RUN_DIR%"
mkdir "%RUN_DIR%"
echo [预检] 正在筛选上次未通过的用例...
python scripts\cases\make_retest.py "%PREV_RUN_ABS%" -o "%RUN_DIR%\cases.json"
if errorlevel 1 (
  echo [预检] 没有需要重测的用例或上次结果无效
  popd
  exit /b 1
)
set "APP_ID="
for /f %%i in ('python scripts\run_prepare.py "app.apk" --out "%RUN_DIR%" --mode cases --label "%PERSONA%" --input "%PREV_RUN_ABS%\cases.json" --print-appid') do set "APP_ID=%%i"
if not defined APP_ID (
  echo [预检] 无法读取 APK 信息或手机未连接，已停止
  popd
  exit /b 1
)
call :confirm "重测上次未通过用例: %PERSONA%  包名=%APP_ID%  每条最多 %CASE_TURNS% 轮"
if errorlevel 1 (
  popd
  exit /b 0
)
goto run_agent

:prep_new
if not defined MAX_TURNS set "MAX_TURNS=150"
if not defined CLEAR_DATA set "CLEAR_DATA=true"
if not defined NO_GRANT set "NO_GRANT=true"
set "PERSONA=new_%TS%"
set "RUN_DIR=results\%PERSONA%"
if exist "%RUN_DIR%" rmdir /s /q "%RUN_DIR%"
mkdir "%RUN_DIR%"
set "APP_ID="
for /f %%i in ('python scripts\run_prepare.py "app.apk" --out "%RUN_DIR%" --mode new --label "%PERSONA%" --print-appid') do set "APP_ID=%%i"
if not defined APP_ID (
  echo [预检] 无法读取 APK 信息或手机未连接，已停止
  popd
  exit /b 1
)
call :confirm "新用户探索测试: %PERSONA%  包名=%APP_ID%  最多 %MAX_TURNS% 轮（会先清空应用数据）"
if errorlevel 1 (
  popd
  exit /b 0
)
goto run_agent

:run_agent
echo 开始测试 PERSONA=%PERSONA% MODE=%MODE% APP_ID=%APP_ID%
echo 日志文件: %RUN_DIR%\local-run.log
E:\Git\Git\bin\bash.exe scripts\android\run_agent.sh > "%RUN_DIR%\local-run.log" 2>&1
set "RC=%ERRORLEVEL%"
echo 测试结束 exit=%RC%
type "%RUN_DIR%\local-run.log"
if exist "%RUN_DIR%\summary.md" (
  echo.
  echo ========== 测试总结 ==========
  python -c "import sys;sys.stdout.reconfigure(errors='replace');print(open(sys.argv[1],encoding='utf-8',errors='replace').read())" "%RUN_DIR%\summary.md"
)
echo 结果目录: %RUN_DIR%
popd
exit /b %RC%

:confirm
if defined NO_CONFIRM exit /b 0
echo.
echo %~1
set "OK="
set /p "OK=按回车继续，输入 N 取消: "
if /I "%OK%"=="N" exit /b 1
exit /b 0

:usage
echo 用法:
echo   run_test.cmd cases ^<用例文件^> [APK路径] [每条轮数]
echo   run_test.cmd new   [APK路径] [最大轮数]
echo   run_test.cmd retest ^<上次结果目录^> [APK路径] [每条轮数]
echo 示例:
echo   run_test.cmd cases 用例.xlsx E:\apk\XLink.apk 60
echo   run_test.cmd new E:\apk\XLink.apk 150
echo   run_test.cmd retest results\cases_20261223_094447 E:\apk\XLink.apk 60
exit /b 1

:usage_retest
echo 用法: run_test.cmd retest ^<上次结果目录^> [APK路径] [每条轮数]
echo 示例: run_test.cmd retest results\cases_20261223_094447 E:\apk\XLink.apk 60
exit /b 1

:usage_cases
echo 用法: run_test.cmd cases ^<用例文件(.xlsx/.csv/.md)^> [APK路径] [每条轮数]
echo 示例: run_test.cmd cases 用例.xlsx E:\apk\XLink.apk 60
exit /b 1
