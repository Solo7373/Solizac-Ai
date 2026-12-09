@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start_overnight.ps1" -DurationMinutes 210
if errorlevel 1 pause

