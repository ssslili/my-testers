@echo off
chcp 936 >nul
rem 固定网关与工具路径配置
rem 用法1: setup_env.cmd sk-hm-你的key
rem 用法2: 已设置过 LLM_API_KEY 或存在 llm_key.txt 时，直接 setup_env.cmd
rem 说明: 在 CMD 窗口直接运行本脚本后，变量只在当前窗口有效

if not defined ANDROID_HOME if defined ANDROID_SDK_ROOT set "ANDROID_HOME=%ANDROID_SDK_ROOT%"
if not defined ANDROID_HOME set "ANDROID_HOME=%LOCALAPPDATA%\Android\Sdk"
if not defined GIT_BASH for /f "delims=" %%G in ('where git.exe 2^>nul') do if not defined GIT_BASH if exist "%%~dpG..\bin\bash.exe" set "GIT_BASH=%%~dpG..\bin\bash.exe"
if not defined GIT_BASH set "GIT_BASH=%ProgramFiles%\Git\bin\bash.exe"
if not exist "%GIT_BASH%" (
  echo Missing Git Bash. Set GIT_BASH to the full path of bash.exe.
  exit /b 1
)
for %%G in ("%GIT_BASH%") do set "PATH=%%~dpG..\usr\bin;%ANDROID_HOME%\platform-tools;%ANDROID_HOME%\emulator;%APPDATA%\npm;%PATH%"
set "LLM_BASE_URL=https://hmapp.sprocomm.com:6443/hm-api/ai-hub"
set "MODEL=deepseek-flash"

if not "%~1"=="" set "LLM_API_KEY=%~1"
if not defined LLM_API_KEY if exist "%~dp0llm_key.txt" set /p LLM_API_KEY=<"%~dp0llm_key.txt"
if not defined LLM_API_KEY set /p "LLM_API_KEY=请输入网关key(sk-hm-开头): "

if not defined LLM_API_KEY (
  echo 未设置 LLM_API_KEY，已退出
  exit /b 1
)

echo 已设置 ANDROID_HOME=%ANDROID_HOME%
echo 已设置 MODEL=%MODEL%
echo 已设置 LLM_BASE_URL=%LLM_BASE_URL%
echo 已设置 LLM_API_KEY=已设置
exit /b 0
