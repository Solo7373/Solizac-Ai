@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Solizac AI Launcher

set "PYTHONIOENCODING=utf-8"

if exist "D:\AI\venv\Scripts\python.exe" (
  set "PYTHON=D:\AI\venv\Scripts\python.exe"
) else (
  set "PYTHON=python"
)

:menu
cls
echo.
echo   ========================================
echo    Solizac AI
echo   ========================================
echo.
echo    1  Guest demo - no sign-in, no key
echo    2  My account - demo engine
echo    3  My account - Solizac Teacher
echo    4  Open Solizac in the browser
echo    5  Stop the running Solizac server
echo    6  Exit
echo.
choice /C 123456 /N /M "  Choose [1-6]: "
if errorlevel 6 goto end
if errorlevel 5 goto stop_server
if errorlevel 4 goto open_browser
if errorlevel 3 goto teacher
if errorlevel 2 goto local_demo
if errorlevel 1 goto guest_demo
goto menu

:guest_demo
call :check_port
if errorlevel 1 goto menu
set "SOLIZAC_ENV=development"
set "SOLIZAC_PROVIDER=demo"
set "SOLIZAC_DEMO_ACCESS=1"
set "SOLIZAC_DEV_LOGIN=0"
set "SOLIZAC_GEMINI_API_KEY="
echo.
echo   Starting the free guest demo...
start "" powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 3; Start-Process 'http://127.0.0.1:8765/'"
"%PYTHON%" -m prototype
echo.
echo   Solizac stopped.
pause
goto menu

:local_demo
call :check_port
if errorlevel 1 goto menu
set "SOLIZAC_ENV=development"
set "SOLIZAC_PROVIDER=demo"
set "SOLIZAC_DEMO_ACCESS=0"
set "SOLIZAC_DEV_LOGIN=0"
set "SOLIZAC_GEMINI_API_KEY="
echo.
echo   Starting the local account demo. The email code is shown on the sign-in card.
start "" powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 3; Start-Process 'http://127.0.0.1:8765/'"
"%PYTHON%" -m prototype
echo.
echo   Solizac stopped.
pause
goto menu

:teacher
call :check_port
if errorlevel 1 goto menu
set "SOLIZAC_ENV=development"
set "SOLIZAC_PROVIDER=gemini"
set "SOLIZAC_GEMINI_MODEL=gemini-3.8-flash"
set "SOLIZAC_DEMO_ACCESS=0"
set "SOLIZAC_DEV_LOGIN=0"
set "SOLIZAC_GEMINI_API_KEY="
echo.
echo   Starting Solizac Teacher...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s = Read-Host '  Paste new Gemini API key (hidden)' -AsSecureString; $env:SOLIZAC_GEMINI_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringUni([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s)); if ([string]::IsNullOrWhiteSpace($env:SOLIZAC_GEMINI_API_KEY)) { Write-Host '  No key entered. Returning to the menu.'; exit 1 }; Start-Job { Start-Sleep -Seconds 3; Start-Process 'http://127.0.0.1:8765/' } | Out-Null; & '%PYTHON%' -m prototype"
echo.
echo   Returning to the menu.
pause
goto menu

:open_browser
start "" "http://127.0.0.1:8765/"
goto menu

:stop_server
call :get_port_pid
if not defined PORT_PID (
  echo.
  echo   No Solizac server is listening on port 8765.
  pause
  goto menu
)
powershell -NoProfile -Command "$p = Get-CimInstance Win32_Process -Filter 'ProcessId=%PORT_PID%' -ErrorAction SilentlyContinue; if ($p -and $p.CommandLine -like '*-m prototype*') { Stop-Process -Id %PORT_PID% -Force; exit 0 } else { exit 1 }"
if errorlevel 1 (
  echo.
  echo   Port 8765 belongs to another program. I did not stop it.
) else (
  echo.
  echo   Stopped the Solizac server.
)
pause
goto menu

:check_port
call :get_port_pid
if defined PORT_PID (
  echo.
  echo   Port 8765 is already in use by process %PORT_PID%.
  echo   Choose 4 to open it, or 5 to stop it.
  echo.
  pause
  exit /b 1
)
exit /b 0

:get_port_pid
set "PORT_PID="
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /C:":8765" ^| findstr /C:"LISTENING"') do if not defined PORT_PID set "PORT_PID=%%P"
exit /b 0

:end
endlocal
