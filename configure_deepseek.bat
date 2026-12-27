@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\configure_deepseek.ps1"
set "QF_CODE=%errorlevel%"
pause
exit /b %QF_CODE%
