@echo off
cd /d "%~dp0"
python scripts\cases\gpt.py %*
exit /b %errorlevel%
